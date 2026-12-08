"""Ground-truth block editor patching and paired dataset storage for Docling v2 Studio."""

from __future__ import annotations

import difflib
import json
import re
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from docling_core.types.doc import DoclingDocument, Size, TableCell, TableData
from docling_core.types.doc.base import BoundingBox, CoordOrigin
from docling_core.types.doc.common.reference import ProvenanceItem
from docling_core.types.doc.document import (
    CodeItem,
    DescriptionMetaField,
    FormulaItem,
    ListItem,
    PictureItem,
    PictureMeta,
    SectionHeaderItem,
    SummaryMetaField,
    TableItem,
    TextItem,
    TitleItem,
)
from docling_core.types.doc.labels import DocItemLabel
from pydantic import BaseModel, Field

from backend.accessibility import audit_wcag_compliance, latex_to_spoken_plain_text
from backend.exporters import (
    _label_name,
    _normalize_bbox,
    _page_dimensions,
    _safe_text,
    build_accessible_html_body,
    export_doclang_text,
    export_markdown,
    export_native_html,
    export_to_latex,
    extract_figures,
    inline_fragments,
    inline_group_parent,
    join_inline_fragments,
    wrap_standalone_accessible_html,
)
from backend.publishers import export_to_epub3, export_to_lms_html

EditableLabel = Literal[
    "title",
    "section_header",
    "text",
    "formula",
    "list_item",
    "caption",
    "code",
    "footnote",
    "table",
    "picture",
]


class TableCellEdit(BaseModel):
    start_row_offset_idx: int
    end_row_offset_idx: int
    start_col_offset_idx: int
    end_col_offset_idx: int
    row_span: int = 1
    col_span: int = 1
    column_header: bool = False
    row_header: bool = False
    text: str = ""


class EditedBlock(BaseModel):
    self_ref: str | None = None
    merged_refs: list[str] = Field(default_factory=list)
    page_no: int = 1
    label: EditableLabel = "text"
    text: str = ""
    level: int = 1
    enumerated: bool = False
    alt_text: str = ""
    long_description: str = ""
    classification: str = ""
    figure_index: int | None = None
    table_num_rows: int = 0
    table_num_cols: int = 0
    table_cells: list[TableCellEdit] | None = None


class SaveGroundTruthRequest(BaseModel):
    job_id: str
    doc_id: str
    split: Literal["train", "holdout"] = "train"
    notes: str = ""
    blocks: list[EditedBlock]


def _union_prov(provs: list[ProvenanceItem]) -> ProvenanceItem | None:
    """Merge multiple ProvenanceItems on the same page into one enclosing ProvenanceItem."""
    if not provs:
        return None
    if len(provs) == 1:
        return provs[0].model_copy(deep=True)

    first = provs[0]
    page_no = first.page_no
    origin = first.bbox.coord_origin
    same_page = [p for p in provs if p.page_no == page_no and p.bbox.coord_origin == origin]
    if not same_page:
        return first.model_copy(deep=True)

    l = min(p.bbox.l for p in same_page)
    r = max(p.bbox.r for p in same_page)
    if origin == CoordOrigin.BOTTOMLEFT:
        t = max(p.bbox.t for p in same_page)
        b = min(p.bbox.b for p in same_page)
    else:
        t = min(p.bbox.t for p in same_page)
        b = max(p.bbox.b for p in same_page)

    return ProvenanceItem(
        page_no=page_no,
        bbox=BoundingBox(l=l, t=t, r=r, b=b, coord_origin=origin),
        charspan=(0, 0),
    )


def _extract_table_cells(table_item: TableItem, doc: DoclingDocument) -> list[dict[str, Any]]:
    """Extract editable cell descriptors for a TableItem."""
    cells: list[dict[str, Any]] = []
    for cell in table_item.data.table_cells:
        cell_text = cell.text
        if hasattr(cell, "_get_text"):
            try:
                resolved = cell._get_text(doc)
                if resolved:
                    cell_text = resolved
            except Exception:
                pass
        cells.append(
            {
                "start_row_offset_idx": int(cell.start_row_offset_idx),
                "end_row_offset_idx": int(cell.end_row_offset_idx),
                "start_col_offset_idx": int(cell.start_col_offset_idx),
                "end_col_offset_idx": int(cell.end_col_offset_idx),
                "row_span": int(cell.row_span or 1),
                "col_span": int(cell.col_span or 1),
                "column_header": bool(cell.column_header),
                "row_header": bool(cell.row_header),
                "text": _safe_text(cell_text),
            }
        )
    cells.sort(key=lambda c: (c["start_row_offset_idx"], c["start_col_offset_idx"]))
    return cells


def _rich_table_group_refs(doc: DoclingDocument) -> set[str]:
    """Collect #/groups/N references owned by RichTableCells so we don't duplicate them as loose blocks."""
    refs: set[str] = set()
    for table in doc.tables:
        for cell in table.data.table_cells:
            ref = getattr(cell, "ref", None)
            if ref is not None and getattr(ref, "cref", None):
                refs.add(ref.cref)
    return refs


def extract_editable_blocks(doc_dict: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten a DoclingDocument dict into an ordered list of editable blocks."""
    doc = DoclingDocument.model_validate(doc_dict)
    dims = _page_dimensions(doc)
    table_group_refs = _rich_table_group_refs(doc)
    blocks: list[dict[str, Any]] = []

    pic_ref_to_index = {
        getattr(p, "self_ref", f"#/pictures/{i}"): i + 1
        for i, p in enumerate(doc.pictures)
    }

    last_page_no = 1
    consumed_refs: set[str] = set()
    for idx, (item, level) in enumerate(doc.iterate_items()):
        parent_ref = getattr(getattr(item, "parent", None), "cref", None)
        if parent_ref in table_group_refs:
            continue
        if getattr(item, "self_ref", None) in consumed_refs:
            continue
        item = inline_group_parent(item, doc) or item
        raw_label = _label_name(item)
        provs = getattr(item, "prov", None) or []
        if provs:
            page_no = int(provs[0].page_no)
            last_page_no = page_no
        else:
            page_no = last_page_no
        norm_bbox = None
        if provs and page_no in dims:
            pw, ph = dims[page_no]
            cand_bbox = _normalize_bbox(provs[0].bbox, pw, ph)
            if cand_bbox and cand_bbox["x1"] > cand_bbox["x0"] and cand_bbox["y1"] > cand_bbox["y0"]:
                norm_bbox = cand_bbox

        text = ""
        editable = True
        item_level = int(getattr(item, "level", level) or 1)
        enumerated = bool(getattr(item, "enumerated", False))
        table_num_rows = 0
        table_num_cols = 0
        table_cells: list[dict[str, Any]] | None = None
        alt_text = ""
        long_description = ""
        classification = ""
        figure_index: int | None = None

        if isinstance(item, TableItem) or raw_label == "table":
            label = "table"
            editable = True
            table_num_rows = int(item.data.num_rows)
            table_num_cols = int(item.data.num_cols)
            table_cells = _extract_table_cells(item, doc)
            text = f"Table ({table_num_rows} rows × {table_num_cols} cols)"
        elif isinstance(item, PictureItem) or raw_label == "picture":
            label = "picture"
            figure_index = pic_ref_to_index.get(getattr(item, "self_ref", ""), None)
            try:
                text = _safe_text(item.caption_text(doc))
            except Exception:
                text = ""
            meta = getattr(item, "meta", None)
            if meta is not None:
                if getattr(meta, "summary", None) and getattr(meta.summary, "text", None):
                    alt_text = _safe_text(meta.summary.text)
                if getattr(meta, "description", None) and getattr(meta.description, "text", None):
                    long_description = _safe_text(meta.description.text)
                if getattr(meta, "classification", None) and getattr(meta.classification, "predictions", None):
                    top_pred = meta.classification.predictions[0]
                    classification = _safe_text(getattr(top_pred, "class_name", "")).replace("_", " ").title()
            if not long_description:
                for ann in getattr(item, "annotations", None) or []:
                    if getattr(ann, "text", None):
                        long_description = _safe_text(ann.text)
                        break
        elif isinstance(item, TitleItem) or raw_label == "title":
            label = "title"
            text = _safe_text(getattr(item, "text", ""))
        elif isinstance(item, SectionHeaderItem) or raw_label == "section_header":
            label = "section_header"
            text = _safe_text(getattr(item, "text", ""))
        elif isinstance(item, FormulaItem) or raw_label == "formula":
            label = "formula"
            text = _safe_text(getattr(item, "text", ""))
        elif isinstance(item, ListItem) or raw_label == "list_item":
            label = "list_item"
            text = _safe_text(getattr(item, "text", ""))
        elif isinstance(item, CodeItem) or raw_label == "code":
            label = "code"
            text = _safe_text(getattr(item, "text", ""))
        elif raw_label == "caption":
            label = "caption"
            text = _safe_text(getattr(item, "text", ""))
        elif raw_label in ("footnote", "page_footer", "page_header"):
            label = "footnote"
            text = _safe_text(getattr(item, "text", ""))
        else:
            label = "text"
            text = _safe_text(getattr(item, "text", ""))

        merged_refs = [getattr(item, "self_ref")] if getattr(item, "self_ref", None) else []
        fragments, inline_refs = inline_fragments(item, doc)
        if fragments:
            # Start the editor with the paragraph already merged: prose + $inline math$.
            text = join_inline_fragments(fragments, lambda t: t, lambda m: f"${m}$")
            consumed_refs.update(inline_refs)
            merged_refs += sorted(inline_refs - set(merged_refs))

        blocks.append(
            {
                "index": len(blocks),
                "self_ref": getattr(item, "self_ref", None),
                "merged_refs": merged_refs,
                "page_no": page_no,
                "label": label,
                "text": text,
                "level": item_level,
                "enumerated": enumerated,
                "editable": editable,
                "alt_text": alt_text,
                "long_description": long_description,
                "classification": classification,
                "figure_index": figure_index,
                "table_num_rows": table_num_rows,
                "table_num_cols": table_num_cols,
                "table_cells": table_cells,
                "bbox": norm_bbox,
            }
        )
    return blocks


def _clone_table_data_detached(
    orig_table: TableItem,
    raw_doc: DoclingDocument,
    edited_cells: list[TableCellEdit] | None = None,
) -> tuple[TableData, bool]:
    """Copy TableData while converting RichTableCells to detached TableCells
    and applying any user cell edits. Returns (TableData, any_cell_changed)."""
    edit_lookup: dict[tuple[int, int], TableCellEdit] = {}
    if edited_cells:
        for ec in edited_cells:
            edit_lookup[(ec.start_row_offset_idx, ec.start_col_offset_idx)] = ec

    detached_cells: list[TableCell] = []
    changed = False
    for cell in orig_table.data.table_cells:
        cell_text = cell.text
        if hasattr(cell, "_get_text"):
            try:
                resolved = cell._get_text(raw_doc)
                if resolved:
                    cell_text = resolved
            except Exception:
                pass
        key = (int(cell.start_row_offset_idx), int(cell.start_col_offset_idx))
        if key in edit_lookup:
            new_text = edit_lookup[key].text.strip()
            if new_text != _safe_text(cell_text):
                changed = True
            cell_text = new_text
        detached_cells.append(
            TableCell(
                bbox=cell.bbox.model_copy(deep=True) if cell.bbox else None,
                row_span=cell.row_span,
                col_span=cell.col_span,
                start_row_offset_idx=cell.start_row_offset_idx,
                end_row_offset_idx=cell.end_row_offset_idx,
                start_col_offset_idx=cell.start_col_offset_idx,
                end_col_offset_idx=cell.end_col_offset_idx,
                text=cell_text,
                column_header=cell.column_header,
                row_header=cell.row_header,
                row_section=cell.row_section,
                fillable=cell.fillable,
            )
        )
    return (
        TableData(
            table_cells=detached_cells,
            num_rows=orig_table.data.num_rows,
            num_cols=orig_table.data.num_cols,
        ),
        changed,
    )


def apply_block_edits(
    raw_doc_dict: dict[str, Any],
    edited_blocks: list[EditedBlock],
) -> tuple[DoclingDocument, dict[str, Any]]:
    """Rebuild a DoclingDocument from edited blocks while preserving pages, bboxes, tables & figures."""
    raw_doc = DoclingDocument.model_validate(raw_doc_dict)
    ref_map: dict[str, Any] = {}
    for item, _lvl in raw_doc.iterate_items():
        ref = getattr(item, "self_ref", None)
        if ref:
            ref_map[ref] = item

    new_doc = DoclingDocument(
        name=raw_doc.name,
        origin=raw_doc.origin.model_copy(deep=True) if raw_doc.origin else None,
    )
    for page_no, page in sorted(raw_doc.pages.items()):
        new_doc.add_page(
            page_no=int(page_no),
            size=page.size.model_copy(deep=True),
            image=page.image.model_copy(deep=True) if page.image else None,
        )

    blocks_changed = 0
    blocks_merged = 0
    blocks_added = 0
    label_transitions: Counter[tuple[str, str]] = Counter()
    kept_refs: set[str] = set()

    for block in edited_blocks:
        refs = [r for r in (block.merged_refs or ([block.self_ref] if block.self_ref else [])) if r in ref_map]
        for r in refs:
            kept_refs.add(r)

        # Inline-group fragments belong to their paragraph; they are not user merges.
        primary_refs = [r for r in refs if inline_group_parent(ref_map[r], raw_doc) is None] or refs
        if not refs:
            blocks_added += 1
        elif len(primary_refs) > 1:
            blocks_merged += len(primary_refs) - 1
            blocks_changed += 1
        else:
            orig_item = ref_map[primary_refs[0]]
            orig_label = _label_name(orig_item)
            orig_text = _safe_text(getattr(orig_item, "text", ""))
            fragments, _ = inline_fragments(orig_item, raw_doc)
            if fragments:
                orig_text = join_inline_fragments(fragments, lambda t: t, lambda m: f"${m}$")
            if orig_label != block.label:
                label_transitions[(orig_label, block.label)] += 1
                blocks_changed += 1
            elif block.label not in ("table", "picture") and orig_text != block.text.strip():
                blocks_changed += 1
            elif block.label == "section_header" and int(getattr(orig_item, "level", 1) or 1) != block.level:
                blocks_changed += 1
            elif block.label == "list_item" and bool(getattr(orig_item, "enumerated", False)) != block.enumerated:
                blocks_changed += 1

        provs: list[ProvenanceItem] = []
        for r in refs:
            provs.extend(getattr(ref_map[r], "prov", None) or [])
        merged_prov = _union_prov(provs)
        if merged_prov is None and block.page_no >= 1:
            target_pno = int(block.page_no)
            if target_pno not in new_doc.pages and target_pno > 1:
                new_doc.add_page(page_no=target_pno, size=Size(width=612.0, height=792.0))
            if target_pno in new_doc.pages:
                merged_prov = ProvenanceItem(
                    page_no=target_pno,
                    bbox=BoundingBox(l=0.0, t=0.0, r=0.0, b=0.0),
                    charspan=(0, 0),
                )

        text = block.text.strip()
        if block.label == "table":
            orig_table = next((ref_map[r] for r in refs if isinstance(ref_map[r], TableItem)), None)
            if orig_table is not None:
                tdata, table_changed = _clone_table_data_detached(
                    orig_table, raw_doc, edited_cells=block.table_cells
                )
                if table_changed:
                    blocks_changed += 1
                new_doc.add_table(
                    data=tdata,
                    prov=merged_prov,
                )
        elif block.label == "picture":
            orig_pic = next((ref_map[r] for r in refs if isinstance(ref_map[r], PictureItem)), None)
            cap_item = None
            if text:
                cap_item = new_doc.add_text(label=DocItemLabel.CAPTION, text=text, prov=None)

            new_meta: PictureMeta | None = None
            if orig_pic is not None and orig_pic.meta is not None:
                new_meta = orig_pic.meta.model_copy(deep=True)
            if block.alt_text.strip() or block.long_description.strip():
                new_meta = new_meta or PictureMeta()
                if block.alt_text.strip():
                    cleaned_alt = latex_to_spoken_plain_text(block.alt_text.strip())
                    prev_alt = _safe_text(getattr(getattr(orig_pic, "meta", None), "summary", None) and orig_pic.meta.summary.text or "")
                    if cleaned_alt != prev_alt:
                        blocks_changed += 1
                    new_meta.summary = SummaryMetaField(text=cleaned_alt, created_by="human-editor")
                if block.long_description.strip():
                    new_desc = block.long_description.strip()
                    prev_desc = _safe_text(getattr(getattr(orig_pic, "meta", None), "description", None) and orig_pic.meta.description.text or "")
                    if new_desc != prev_desc:
                        blocks_changed += 1
                    new_meta.description = DescriptionMetaField(text=new_desc, created_by="human-editor")

            if orig_pic is not None:
                prev_cap = ""
                try:
                    prev_cap = _safe_text(orig_pic.caption_text(raw_doc))
                except Exception:
                    prev_cap = ""
                if text != prev_cap:
                    blocks_changed += 1
                added_pic = new_doc.add_picture(
                    image=orig_pic.image.model_copy(deep=True) if orig_pic.image else None,
                    annotations=list(orig_pic.annotations) if orig_pic.annotations else None,
                    caption=cap_item,
                    prov=merged_prov,
                )
                if new_meta is not None:
                    added_pic.meta = new_meta
            else:
                added_pic = new_doc.add_picture(caption=cap_item, prov=merged_prov)
                if new_meta is not None:
                    added_pic.meta = new_meta
        elif block.label == "title":
            if text:
                new_doc.add_title(text=text, prov=merged_prov)
        elif block.label == "section_header":
            if text:
                new_doc.add_heading(text=text, level=max(1, min(6, block.level)), prov=merged_prov)
        elif block.label == "formula":
            if text:
                new_doc.add_text(label=DocItemLabel.FORMULA, text=text, prov=merged_prov)
        elif block.label == "list_item":
            if text:
                new_doc.add_list_item(text=text, enumerated=block.enumerated, prov=merged_prov)
        elif block.label == "code":
            if text:
                new_doc.add_code(text=text, prov=merged_prov)
        elif block.label == "caption":
            if text:
                new_doc.add_text(label=DocItemLabel.CAPTION, text=text, prov=merged_prov)
        elif block.label == "footnote":
            if text:
                new_doc.add_text(label=DocItemLabel.FOOTNOTE, text=text, prov=merged_prov)
        else:
            if text:
                new_doc.add_text(label=DocItemLabel.TEXT, text=text, prov=merged_prov)

    blocks_deleted = max(0, len(ref_map) - len(kept_refs))
    edit_stats = {
        "raw_block_count": len(ref_map),
        "corrected_block_count": len(edited_blocks),
        "blocks_changed": blocks_changed,
        "blocks_merged": blocks_merged,
        "blocks_added": blocks_added,
        "blocks_deleted": blocks_deleted,
        "label_changes": [
            {"from": src, "to": dst, "count": cnt}
            for (src, dst), cnt in label_transitions.most_common()
        ],
    }
    return new_doc, edit_stats


class DatasetStore:
    """Manages paired raw/corrected ground-truth samples under dataset/<doc_id>/."""

    def __init__(self, dataset_dir: Path, corpus_dir: Path) -> None:
        self.dataset_dir = dataset_dir
        self.corpus_dir = corpus_dir
        self.dataset_dir.mkdir(parents=True, exist_ok=True)

    def _safe_doc_id(self, doc_id: str) -> str:
        cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", doc_id.strip()).strip("_")
        if not cleaned:
            raise ValueError("doc_id must contain letters or numbers.")
        return cleaned

    def load_corpus_manifest(self) -> list[dict[str, Any]]:
        manifest_path = self.corpus_dir / "manifest.json"
        if not manifest_path.is_file():
            return []
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))
        saved_map = {s["doc_id"]: s for s in self.list_samples()}
        for item in entries:
            saved = saved_map.get(item["id"])
            item["captured"] = saved is not None
            item["saved_summary"] = saved
        return entries

    def save_ground_truth(
        self,
        req: SaveGroundTruthRequest,
        job: dict[str, Any],
        job_dir: Path,
    ) -> dict[str, Any]:
        doc_id = self._safe_doc_id(req.doc_id)
        sample_dir = self.dataset_dir / doc_id
        raw_dir = sample_dir / "raw"
        corr_dir = sample_dir / "corrected"
        pages_dir = sample_dir / "pages"
        figs_dir = sample_dir / "figures"

        for d in (raw_dir, corr_dir, pages_dir, figs_dir):
            d.mkdir(parents=True, exist_ok=True)

        # 1. Copy original scanned page PNGs & extracted figure crops
        src_pages_dir = job_dir / "pages"
        copied_pages: list[str] = []
        if src_pages_dir.is_dir():
            for png in sorted(src_pages_dir.glob("*.png")):
                shutil.copy2(png, pages_dir / png.name)
                copied_pages.append(f"pages/{png.name}")

        src_figs_dir = job_dir / "figures"
        if src_figs_dir.is_dir():
            for png in sorted(src_figs_dir.glob("*.png")):
                shutil.copy2(png, figs_dir / png.name)

        # 2. Save untouched raw Step 3 outputs (preferring immutable raw_docling.json snapshot
        # so live view/export syncing never overwrites the true raw baseline)
        raw_snap = job_dir / "raw_docling.json"
        if raw_snap.is_file():
            raw_doc_dict = json.loads(raw_snap.read_text(encoding="utf-8"))
            raw_doc_obj = DoclingDocument.model_validate(raw_doc_dict)
            _, raw_figs_by_ref = extract_figures(raw_doc_obj, figs_dir, job_id=req.job_id)
            raw_standalone_body, _ = build_accessible_html_body(
                raw_doc_obj, raw_figs_by_ref, embed_figure_data_uris=True
            )
            raw_standalone_html = wrap_standalone_accessible_html(
                title=f"{doc_id} (Raw Docling Output)",
                body_html=raw_standalone_body,
                pipeline_label=f"Docling v2 ({job.get('pipeline_name', job.get('pipeline', ''))})",
            )
            raw_native_html = export_native_html(raw_doc_obj)
            raw_doclang = export_doclang_text(raw_doc_obj)
            raw_md = export_markdown(raw_doc_obj)
            raw_latex = export_to_latex(raw_doc_obj, title=f"{doc_id} (Raw)")
        else:
            raw_doc_dict = job["outputs"]["json"]
            raw_md = job["outputs"].get("markdown", "")
            raw_doclang = job["outputs"].get("doclang", "")
            raw_native_html = job["outputs"].get("native_html", "")
            raw_latex = job["outputs"].get("latex", "")
            raw_standalone_html = wrap_standalone_accessible_html(
                title=f"{doc_id} (Raw Docling Output)",
                body_html=job["outputs"].get("accessible_html", ""),
                pipeline_label=f"Docling v2 ({job.get('pipeline_name', job.get('pipeline', ''))})",
            )
            job_html_exports = list((job_dir / "exports").glob("*.html"))
            for candidate in job_html_exports:
                if not candidate.name.endswith((".native.html", ".lms.html")):
                    raw_standalone_html = candidate.read_text(encoding="utf-8")
                    break

        (raw_dir / "docling.json").write_text(
            json.dumps(raw_doc_dict, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (raw_dir / "output.html").write_text(raw_standalone_html, encoding="utf-8")
        (raw_dir / "output.native.html").write_text(raw_native_html, encoding="utf-8")
        (raw_dir / "output.doclang.txt").write_text(raw_doclang, encoding="utf-8")
        (raw_dir / "output.md").write_text(raw_md, encoding="utf-8")
        (raw_dir / "output.tex").write_text(raw_latex, encoding="utf-8")

        # 3. Rebuild corrected DoclingDocument from user block edits
        block_base_file = job_dir / "block_base_docling.json"
        block_base_dict = (
            json.loads(block_base_file.read_text(encoding="utf-8"))
            if block_base_file.is_file()
            else raw_doc_dict
        )
        corrected_doc, edit_stats = apply_block_edits(block_base_dict, req.blocks)
        _, figs_by_ref = extract_figures(corrected_doc, figs_dir, job_id=req.job_id)

        corr_body_html, _ = build_accessible_html_body(
            corrected_doc, figs_by_ref, embed_figure_data_uris=False
        )
        corr_standalone_body, _ = build_accessible_html_body(
            corrected_doc, figs_by_ref, embed_figure_data_uris=True
        )
        corr_standalone_html = wrap_standalone_accessible_html(
            title=f"{doc_id} (Ground Truth)",
            body_html=corr_standalone_body,
            pipeline_label=f"Docling v2 Ground Truth ({req.split})",
        )
        corr_lms_html = export_to_lms_html(
            corrected_doc,
            figs_by_ref,
            title=doc_id,
        )
        corr_epub_bytes = export_to_epub3(
            corrected_doc,
            figs_by_ref,
            title=doc_id,
            pipeline_label=f"Docling v2 Ground Truth ({req.split})",
        )
        corr_native_html = export_native_html(corrected_doc)
        corr_md = export_markdown(corrected_doc)
        corr_doclang = export_doclang_text(corrected_doc)
        corr_latex = export_to_latex(corrected_doc, title=doc_id)
        corr_dict = corrected_doc.export_to_dict()

        (corr_dir / "docling.json").write_text(
            json.dumps(corr_dict, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (corr_dir / "output.html").write_text(corr_standalone_html, encoding="utf-8")
        (corr_dir / "output.lms.html").write_text(corr_lms_html, encoding="utf-8")
        (corr_dir / "output.epub").write_bytes(corr_epub_bytes)
        (corr_dir / "output.native.html").write_text(corr_native_html, encoding="utf-8")
        (corr_dir / "output.doclang.txt").write_text(corr_doclang, encoding="utf-8")
        (corr_dir / "output.md").write_text(corr_md, encoding="utf-8")
        (corr_dir / "output.tex").write_text(corr_latex, encoding="utf-8")
        (corr_dir / "blocks.json").write_text(
            json.dumps([b.model_dump() for b in req.blocks], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        # 4. Compute objective diff metrics (raw vs corrected) & WCAG 2.2 AA audit
        md_ratio = round(difflib.SequenceMatcher(None, raw_md, corr_md).ratio(), 4)
        doclang_ratio = round(difflib.SequenceMatcher(None, raw_doclang, corr_doclang).ratio(), 4)
        wcag_audit = audit_wcag_compliance(corrected_doc)

        meta = {
            "doc_id": doc_id,
            "split": req.split,
            "job_id": req.job_id,
            "source_filename": job["filename"],
            "pipeline": job["pipeline"],
            "pipeline_name": job.get("pipeline_name", job["pipeline"]),
            "resolved_engine": job.get("resolved_engine", ""),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "notes": req.notes.strip(),
            "pages": copied_pages,
            "page_count": len(copied_pages) or job.get("page_count", 1),
            "metrics": {
                "markdown_similarity": md_ratio,
                "doclang_similarity": doclang_ratio,
                "raw_markdown_chars": len(raw_md),
                "corrected_markdown_chars": len(corr_md),
                "wcag_score": wcag_audit["score"],
                "wcag_status": wcag_audit["status"],
                **edit_stats,
            },
            "paths": {
                "raw_json": "raw/docling.json",
                "raw_html": "raw/output.html",
                "raw_doclang": "raw/output.doclang.txt",
                "corrected_json": "corrected/docling.json",
                "corrected_html": "corrected/output.html",
                "corrected_doclang": "corrected/output.doclang.txt",
            },
        }
        (sample_dir / "meta.json").write_text(
            json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        return {
            "meta": meta,
            "wcag_audit": wcag_audit,
            "corrected_preview_html": corr_body_html,
            "corrected_lms_html": corr_lms_html,
            "corrected_doclang": corr_doclang,
            "corrected_markdown": corr_md,
        }

    def list_samples(self) -> list[dict[str, Any]]:
        samples: list[dict[str, Any]] = []
        if not self.dataset_dir.exists():
            return samples
        for d in sorted(self.dataset_dir.iterdir()):
            meta_file = d / "meta.json"
            if meta_file.is_file():
                try:
                    samples.append(json.loads(meta_file.read_text(encoding="utf-8")))
                except Exception:
                    continue
        return samples

    def get_sample(self, doc_id: str) -> dict[str, Any] | None:
        safe_id = self._safe_doc_id(doc_id)
        sample_dir = self.dataset_dir / safe_id
        meta_file = sample_dir / "meta.json"
        if not meta_file.is_file():
            return None
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        blocks_file = sample_dir / "corrected" / "blocks.json"
        blocks = json.loads(blocks_file.read_text(encoding="utf-8")) if blocks_file.is_file() else []
        # Hydrate editable table_cells / picture metadata for samples saved before those fields existed
        corr_json = sample_dir / "corrected" / "docling.json"
        needs_table = any(b.get("label") == "table" and not b.get("table_cells") for b in blocks)
        needs_pic = any(b.get("label") == "picture" and b.get("figure_index") is None for b in blocks)
        if corr_json.is_file() and (needs_table or needs_pic):
            try:
                corr_doc = DoclingDocument.model_validate(json.loads(corr_json.read_text(encoding="utf-8")))
                tables_iter = iter(corr_doc.tables)
                pics_iter = enumerate(corr_doc.pictures, start=1)
                for b in blocks:
                    if b.get("label") == "table" and not b.get("table_cells"):
                        t_item = next(tables_iter, None)
                        if t_item is not None:
                            b["table_num_rows"] = int(t_item.data.num_rows)
                            b["table_num_cols"] = int(t_item.data.num_cols)
                            b["table_cells"] = _extract_table_cells(t_item, corr_doc)
                    elif b.get("label") == "picture" and b.get("figure_index") is None:
                        p_pair = next(pics_iter, None)
                        if p_pair is not None:
                            p_idx, p_item = p_pair
                            b["figure_index"] = p_idx
                            p_meta = getattr(p_item, "meta", None)
                            if p_meta is not None:
                                if not b.get("alt_text") and getattr(p_meta, "summary", None):
                                    b["alt_text"] = _safe_text(getattr(p_meta.summary, "text", ""))
                                if not b.get("long_description") and getattr(p_meta, "description", None):
                                    b["long_description"] = _safe_text(getattr(p_meta.description, "text", ""))
            except Exception:
                pass
        return {"meta": meta, "blocks": blocks}

    def get_sample_file(self, doc_id: str, variant: str, fmt: str) -> tuple[Path, str] | None:
        if variant not in ("raw", "corrected"):
            return None
        safe_id = self._safe_doc_id(doc_id)
        file_map = {
            "json": ("docling.json", "application/json; charset=utf-8"),
            "html": ("output.html", "text/html; charset=utf-8"),
            "epub": ("output.epub", "application/epub+zip"),
            "lms_html": ("output.lms.html", "text/html; charset=utf-8"),
            "native_html": ("output.native.html", "text/html; charset=utf-8"),
            "doclang": ("output.doclang.txt", "text/plain; charset=utf-8"),
            "md": ("output.md", "text/markdown; charset=utf-8"),
            "tex": ("output.tex", "application/x-tex; charset=utf-8"),
        }
        if fmt not in file_map:
            return None
        fname, media_type = file_map[fmt]
        var_dir = self.dataset_dir / safe_id / variant
        target = var_dir / fname
        if not target.is_file() and fmt in ("epub", "lms_html") and (var_dir / "docling.json").is_file():
            try:
                doc = DoclingDocument.model_validate(
                    json.loads((var_dir / "docling.json").read_text(encoding="utf-8"))
                )
                figs_dir = self.dataset_dir / safe_id / "figures"
                _, figs_by_ref = extract_figures(doc, figs_dir, job_id=safe_id)
                if fmt == "epub":
                    target.write_bytes(
                        export_to_epub3(doc, figs_by_ref, title=safe_id, pipeline_label=f"Docling v2 ({variant})")
                    )
                else:
                    target.write_text(export_to_lms_html(doc, figs_by_ref, title=safe_id), encoding="utf-8")
            except Exception:
                return None
        if not target.is_file():
            return None
        return target, media_type

    def delete_sample(self, doc_id: str) -> bool:
        """Delete a saved ground-truth sample directory from dataset/<doc_id>/."""
        try:
            safe_id = self._safe_doc_id(doc_id)
        except ValueError:
            return False
        root = self.dataset_dir.resolve()
        sample_dir = (self.dataset_dir / safe_id).resolve()
        if sample_dir == root or not sample_dir.is_relative_to(root):
            return False
        if not sample_dir.is_dir():
            return False
        shutil.rmtree(sample_dir)
        return True
