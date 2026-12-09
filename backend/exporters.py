"""Multi-format exporters and layout metadata extractors for DoclingDocument."""

from __future__ import annotations

import html
import re
from collections import Counter
from pathlib import Path
from typing import Any

from docling_core.types.doc import DoclingDocument, ImageRefMode, TableData
from docling_core.types.doc.base import CoordOrigin
from docling_core.types.doc.document import (
    CodeItem,
    FormulaItem,
    GroupItem,
    ListItem,
    PictureItem,
    SectionHeaderItem,
    TableItem,
    TextItem,
    TitleItem,
)
from docling_core.types.doc.labels import GroupLabel


def _safe_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _normalize_bbox(
    bbox: Any,
    page_width: float,
    page_height: float,
) -> dict[str, float] | None:
    """Convert a Docling BoundingBox into top-left normalized [0..1] coordinates."""
    if bbox is None or page_width <= 0 or page_height <= 0:
        return None
    l = float(bbox.l)
    r = float(bbox.r)
    t = float(bbox.t)
    b = float(bbox.b)
    origin = getattr(bbox, "coord_origin", CoordOrigin.BOTTOMLEFT)

    if origin == CoordOrigin.BOTTOMLEFT:
        # In PDF bottom-left coordinates, t > b (y increases upward)
        top = page_height - max(t, b)
        bottom = page_height - min(t, b)
    else:
        top = min(t, b)
        bottom = max(t, b)

    left = min(l, r)
    right = max(l, r)

    x0 = max(0.0, min(1.0, left / page_width))
    x1 = max(0.0, min(1.0, right / page_width))
    y0 = max(0.0, min(1.0, top / page_height))
    y1 = max(0.0, min(1.0, bottom / page_height))
    return {
        "x0": round(x0, 4),
        "y0": round(y0, 4),
        "x1": round(x1, 4),
        "y1": round(y1, 4),
    }


def _page_dimensions(doc: DoclingDocument) -> dict[int, tuple[float, float]]:
    dims: dict[int, tuple[float, float]] = {}
    for page_no, page in doc.pages.items():
        if page.size:
            dims[int(page_no)] = (float(page.size.width), float(page.size.height))
    return dims


def _label_name(item: Any) -> str:
    label = getattr(item, "label", None)
    if label is None:
        return type(item).__name__.lower()
    return str(getattr(label, "value", label))


def _inline_dollars_to_mathjax_html(text: str) -> str:
    """Escape HTML while converting inline $...$ into \\(...\\) for MathJax."""
    if not text:
        return ""
    parts = re.split(r"(\$[^$\n]+?\$)", text)
    out: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1 and len(part) >= 2:
            out.append(f"\\({html.escape(part[1:-1].strip())}\\)")
        else:
            out.append(html.escape(part))
    return "".join(out)


def _render_table_data_html(
    tdata: TableData | None,
    *,
    caption: str = "",
    table_id: str = "",
    region_label: str = "Data table",
) -> str:
    """Render a semantic, keyboard-scrollable WCAG 2.2 AA HTML table from Docling TableData."""
    grid = getattr(tdata, "grid", None) if tdata is not None else None
    if not grid:
        return ""

    cap_id = f"{table_id}-cap" if (caption and table_id) else ""
    region_attr = (
        f'aria-labelledby="{html.escape(cap_id)}"'
        if cap_id
        else f'aria-label="{html.escape(caption or region_label)}"'
    )
    parts = [f'<div class="doc-table-wrap" tabindex="0" role="region" {region_attr}><table>']
    if caption:
        id_attr = f' id="{html.escape(cap_id)}"' if cap_id else ""
        parts.append(f"<caption{id_attr}>{_inline_dollars_to_mathjax_html(caption)}</caption>")

    header_rows = []
    body_rows = []
    for row in grid:
        if row and all(getattr(cell, "column_header", False) for cell in row):
            header_rows.append(row)
        else:
            body_rows.append(row)

    def _row_html(row: list[Any], is_header_row: bool) -> str:
        cells_html = []
        seen_coords: set[tuple[int, int]] = set()
        for cell in row:
            r0 = getattr(cell, "start_row_offset_idx", 0)
            c0 = getattr(cell, "start_col_offset_idx", 0)
            if (r0, c0) in seen_coords:
                continue
            seen_coords.add((r0, c0))
            rs = int(getattr(cell, "row_span", 1) or 1)
            cs = int(getattr(cell, "col_span", 1) or 1)
            is_col_hdr = is_header_row or bool(getattr(cell, "column_header", False))
            is_row_hdr = bool(getattr(cell, "row_header", False))
            tag = "th" if (is_col_hdr or is_row_hdr) else "td"
            attrs = []
            if tag == "th":
                attrs.append(f'scope="{"col" if is_col_hdr else "row"}"')
            if rs > 1:
                attrs.append(f'rowspan="{rs}"')
            if cs > 1:
                attrs.append(f'colspan="{cs}"')
            attr_str = (" " + " ".join(attrs)) if attrs else ""
            cell_text = _inline_dollars_to_mathjax_html(_safe_text(getattr(cell, "text", "")))
            cells_html.append(f"<{tag}{attr_str}>{cell_text}</{tag}>")
        return f"<tr>{''.join(cells_html)}</tr>"

    if header_rows:
        parts.append("<thead>" + "".join(_row_html(r, True) for r in header_rows) + "</thead>")
    if body_rows:
        parts.append("<tbody>" + "".join(_row_html(r, False) for r in body_rows) + "</tbody>")
    parts.append("</table></div>")
    return "".join(parts)


def extract_figures(
    doc: DoclingDocument,
    figures_dir: Path,
    job_id: str,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Save cropped figure images and return list + lookup by self_ref (including PictureMeta)."""
    figures_dir.mkdir(parents=True, exist_ok=True)
    dims = _page_dimensions(doc)
    figures: list[dict[str, Any]] = []
    by_ref: dict[str, dict[str, Any]] = {}

    for idx, pic in enumerate(doc.pictures, start=1):
        img = None
        try:
            img = pic.get_image(doc)
        except Exception:
            img = None

        filename = f"fig_{idx:03d}.png"
        out_path = figures_dir / filename
        image_url: str | None = None
        width = 0
        height = 0
        if img is not None:
            img.save(out_path, format="PNG")
            image_url = f"/api/jobs/{job_id}/figures/{filename}"
            width, height = img.size
        elif out_path.is_file():
            # Reuse previously extracted crop when rebuilding from JSON dict
            from PIL import Image as _PILImage

            try:
                with _PILImage.open(out_path) as existing_im:
                    width, height = existing_im.size
                image_url = f"/api/jobs/{job_id}/figures/{filename}"
            except Exception:
                image_url = None

        page_no = 1
        norm_bbox = None
        if pic.prov:
            prov = pic.prov[0]
            page_no = int(prov.page_no)
            if page_no in dims:
                pw, ph = dims[page_no]
                norm_bbox = _normalize_bbox(prov.bbox, pw, ph)

        caption = ""
        try:
            caption = _safe_text(pic.caption_text(doc))
        except Exception:
            caption = ""

        classification = ""
        class_slug = ""
        alt_text = ""
        description = ""
        enriched_by = ""
        chart_table_html = ""
        chart_table_title = ""

        meta = getattr(pic, "meta", None)
        if meta is not None:
            if getattr(meta, "summary", None) and getattr(meta.summary, "text", None):
                alt_text = _safe_text(meta.summary.text)
                enriched_by = _safe_text(getattr(meta.summary, "created_by", "")) or enriched_by
            if getattr(meta, "description", None) and getattr(meta.description, "text", None):
                description = _safe_text(meta.description.text)
                enriched_by = _safe_text(getattr(meta.description, "created_by", "")) or enriched_by
            if getattr(meta, "classification", None) and getattr(meta.classification, "predictions", None):
                top_cls = meta.classification.predictions[0]
                class_slug = _safe_text(getattr(top_cls, "class_name", ""))
                conf = getattr(top_cls, "confidence", None)
                pretty = class_slug.replace("_", " ").title()
                classification = f"{pretty} ({conf:.0%})" if conf is not None else pretty
            if getattr(meta, "tabular_chart", None) and getattr(meta.tabular_chart, "chart_data", None):
                chart_table_title = _safe_text(getattr(meta.tabular_chart, "title", "")) or f"Figure {idx} data"
                chart_table_html = _render_table_data_html(
                    meta.tabular_chart.chart_data,
                    caption=chart_table_title,
                    table_id=f"fig-{idx}-table",
                    region_label=f"Figure {idx} extracted chart data",
                )

        annotations = getattr(pic, "annotations", None) or []
        for ann in annotations:
            if not classification and hasattr(ann, "predicted_classes") and ann.predicted_classes:
                top_cls = ann.predicted_classes[0]
                class_slug = _safe_text(getattr(top_cls, "class_name", ""))
                conf = getattr(top_cls, "confidence", None)
                classification = (
                    f"{class_slug} ({conf:.0%})" if conf is not None else str(class_slug)
                )
            elif not description and hasattr(ann, "text") and ann.text:
                description = _safe_text(ann.text)

        entry = {
            "index": idx,
            "self_ref": getattr(pic, "self_ref", f"#/pictures/{idx - 1}"),
            "page_no": page_no,
            "filename": filename if image_url else None,
            "file_path": str(out_path) if out_path.is_file() else None,
            "url": image_url,
            "width": width,
            "height": height,
            "alt": alt_text,
            "caption": caption,
            "classification": classification,
            "class_slug": class_slug,
            "description": description,
            "enriched_by": enriched_by,
            "chart_table_title": chart_table_title,
            "chart_table_html": chart_table_html,
            "bbox": norm_bbox,
        }
        figures.append(entry)
        by_ref[entry["self_ref"]] = entry

    return figures, by_ref


def extract_layout_elements(doc: DoclingDocument) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Extract normalized bounding boxes and semantic counts for overlay inspection."""
    dims = _page_dimensions(doc)
    elements: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()

    for idx, (item, _level) in enumerate(doc.iterate_items(), start=1):
        label = _label_name(item)
        counts[label] += 1

        text_preview = ""
        if isinstance(item, (TextItem, SectionHeaderItem, TitleItem, ListItem, CodeItem, FormulaItem)):
            text_preview = _safe_text(getattr(item, "text", ""))
        elif isinstance(item, TableItem):
            try:
                df = item.export_to_dataframe(doc=doc)
                text_preview = f"Table ({df.shape[0]} rows x {df.shape[1]} cols)"
            except Exception:
                text_preview = "Table"
        elif isinstance(item, PictureItem):
            try:
                cap = _safe_text(item.caption_text(doc))
                text_preview = cap or "Picture / Figure"
            except Exception:
                text_preview = "Picture / Figure"

        if len(text_preview) > 180:
            text_preview = text_preview[:177] + "..."

        provs = getattr(item, "prov", None) or []
        for p_idx, prov in enumerate(provs):
            page_no = int(prov.page_no)
            if page_no not in dims:
                continue
            pw, ph = dims[page_no]
            norm_bbox = _normalize_bbox(prov.bbox, pw, ph)
            if norm_bbox is None:
                continue
            if norm_bbox["x1"] <= norm_bbox["x0"] or norm_bbox["y1"] <= norm_bbox["y0"]:
                # Skip zero-area synthetic page-anchor provenance (e.g. manually added blocks)
                continue
            elements.append(
                {
                    "id": f"el-{idx}-{p_idx}",
                    "self_ref": getattr(item, "self_ref", f"#/item/{idx}"),
                    "page_no": page_no,
                    "label": label,
                    "text": text_preview,
                    "bbox": norm_bbox,
                }
            )

    return elements, dict(counts)


def _render_table_html(item: TableItem, doc: DoclingDocument, table_num: int = 1) -> str:
    """Render a semantic accessible HTML table from a Docling TableItem."""
    caption = ""
    try:
        caption = _safe_text(item.caption_text(doc))
    except Exception:
        caption = ""

    rendered = _render_table_data_html(
        getattr(item, "data", None),
        caption=caption,
        table_id=f"doc-table-{table_num}",
        region_label=f"Data table {table_num}",
    )
    if rendered:
        return rendered

    # Fallback via dataframe
    try:
        df = item.export_to_dataframe(doc=doc)
        parts = [f'<div class="doc-table-wrap" tabindex="0" role="region" aria-label="Data table {table_num}"><table>']
        if caption:
            parts.append(f"<caption>{_inline_dollars_to_mathjax_html(caption)}</caption>")
        parts.append(
            "<thead><tr>"
            + "".join(f'<th scope="col">{html.escape(str(col))}</th>' for col in df.columns)
            + "</tr></thead>"
        )
        parts.append("<tbody>")
        for _, row in df.iterrows():
            parts.append(
                "<tr>"
                + "".join(f"<td>{html.escape(str(v))}</td>" for v in row.tolist())
                + "</tr>"
            )
        parts.append("</tbody></table></div>")
        return "".join(parts)
    except Exception:
        return '<div class="doc-table-wrap"><p>[Table]</p></div>'


def _clean_latex_formula(raw: str) -> str:
    """Strip outer $$ / \\[ \\] / \\( \\) / $ delimiters so MathJax delimiters are never doubled."""
    text = raw.strip()
    if text.startswith("$$") and text.endswith("$$") and len(text) >= 4 and "$$" not in text[2:-2]:
        text = text[2:-2].strip()
    elif text.startswith(r"\[") and text.endswith(r"\]") and len(text) >= 4 and r"\[" not in text[2:-2]:
        text = text[2:-2].strip()
    elif text.startswith(r"\(") and text.endswith(r"\)") and len(text) >= 4 and r"\(" not in text[2:-2]:
        text = text[2:-2].strip()
    elif text.startswith("$") and text.endswith("$") and len(text) >= 2 and "$" not in text[1:-1]:
        text = text[1:-1].strip()
    return text


InlineFragment = tuple[bool, str]
"""(is_math, content) piece of a paragraph that mixes prose and inline formulas."""


def _is_inline_group(node: Any) -> bool:
    return isinstance(node, GroupItem) and node.label == GroupLabel.INLINE


def _collect_inline_fragments(
    node: Any, doc: DoclingDocument, fragments: list[InlineFragment], refs: set[str]
) -> None:
    """Depth-first walk of an inline group, recording prose/math pieces and member refs."""
    for child_ref in getattr(node, "children", None) or []:
        child = child_ref.resolve(doc)
        refs.add(child.self_ref)
        if isinstance(child, FormulaItem):
            formula = _clean_latex_formula(_safe_text(child.text))
            if formula:
                fragments.append((True, formula))
        elif isinstance(child, TextItem):
            fragments.append((False, child.text or ""))
        _collect_inline_fragments(child, doc, fragments, refs)


def inline_fragments(node: Any, doc: DoclingDocument) -> tuple[list[InlineFragment], set[str]]:
    """Return the inline prose/math pieces of a paragraph plus every ref they consume.

    Granite-Docling emits ``<text>Suppose <formula>f</formula> is ...</text>``; the
    deserializer stores that as an empty-text container whose child is an ``inline``
    group of TextItem/FormulaItem fragments. ``node`` may be that container or the
    inline group itself. Items with their own text yield no fragments.
    """
    if _is_inline_group(node):
        groups = [node]
    elif _safe_text(getattr(node, "text", "")):
        return [], set()
    else:
        groups = [c.resolve(doc) for c in getattr(node, "children", None) or []]
        groups = [g for g in groups if _is_inline_group(g)]
    fragments: list[InlineFragment] = []
    refs: set[str] = set()
    for group in groups:
        refs.add(group.self_ref)
        _collect_inline_fragments(group, doc, fragments, refs)
    return fragments, refs


def join_inline_fragments(
    fragments: list[InlineFragment],
    render_text: Any,
    render_math: Any,
) -> str:
    """Join inline fragments into one line, tidying whitespace in the prose pieces."""
    parts: list[str] = []
    for is_math, content in fragments:
        if is_math:
            parts.append(render_math(content))
        else:
            prose = re.sub(r"\s+", " ", content)
            prose = re.sub(r" ([.,;:!?)])", r"\1", prose)
            parts.append(render_text(prose))
    return re.sub(r" {2,}", " ", "".join(parts)).strip()


def inline_group_parent(item: Any, doc: DoclingDocument) -> Any | None:
    """Return the inline group directly containing ``item``, if any."""
    parent_ref = getattr(item, "parent", None)
    if parent_ref is None:
        return None
    try:
        parent = parent_ref.resolve(doc)
    except Exception:
        return None
    return parent if _is_inline_group(parent) else None


def build_accessible_html_body(
    doc: DoclingDocument,
    figures_by_ref: dict[str, dict[str, Any]],
    *,
    embed_figure_data_uris: bool = False,
) -> tuple[str, dict[int, str]]:
    """Build WCAG-accessible HTML with MathJax LaTeX equations (full + per-page)."""
    import base64
    from io import BytesIO

    page_blocks: dict[int, list[str]] = {}
    all_blocks: list[str] = []

    list_open_page: dict[int, str | None] = {}
    all_list_open: str | None = None

    def _close_all_list() -> None:
        nonlocal all_list_open
        if all_list_open:
            all_blocks.append(f"</{all_list_open}>")
            all_list_open = None

    def _close_page_list(pno: int) -> None:
        tag = list_open_page.get(pno)
        if tag:
            page_blocks.setdefault(pno, []).append(f"</{tag}>")
            list_open_page[pno] = None

    def _append_block(pno: int, snippet: str, is_list_item: bool = False, list_tag: str = "ul") -> None:
        nonlocal all_list_open
        if is_list_item:
            if all_list_open != list_tag:
                _close_all_list()
                all_blocks.append(f"<{list_tag}>")
                all_list_open = list_tag
            all_blocks.append(snippet)

            cur_p = list_open_page.get(pno)
            if cur_p != list_tag:
                _close_page_list(pno)
                page_blocks.setdefault(pno, []).append(f"<{list_tag}>")
                list_open_page[pno] = list_tag
            page_blocks.setdefault(pno, []).append(snippet)
        else:
            _close_all_list()
            _close_page_list(pno)
            all_blocks.append(snippet)
            page_blocks.setdefault(pno, []).append(snippet)

    table_group_refs: set[str] = set()
    for tbl in doc.tables:
        for cell in tbl.data.table_cells:
            cref = getattr(getattr(cell, "ref", None), "cref", None)
            if cref:
                table_group_refs.add(cref)

    consumed_refs: set[str] = set()

    def _text_html(node: Any) -> str:
        """Escaped item text, or its inline group rendered with \\( \\) MathJax math."""
        fragments, refs = inline_fragments(node, doc)
        if not fragments:
            return _inline_dollars_to_mathjax_html(_safe_text(getattr(node, "text", "")))
        consumed_refs.update(refs)
        return join_inline_fragments(
            fragments, html.escape, lambda m: f"\\({html.escape(m)}\\)"
        )

    table_counter = 0
    heading_counter = 0
    last_pno = 1
    for idx, (item, level) in enumerate(doc.iterate_items(), start=1):
        if getattr(getattr(item, "parent", None), "cref", None) in table_group_refs:
            continue
        if getattr(item, "self_ref", None) in consumed_refs:
            continue
        orphan_group = inline_group_parent(item, doc)
        if orphan_group is not None:
            # Inline group with no text container: render the whole group here once.
            item = orphan_group
        label = _label_name(item)
        provs = getattr(item, "prov", None) or []
        if provs:
            pno = int(provs[0].page_no)
            last_pno = pno
        else:
            pno = last_pno
        ref_attr = html.escape(getattr(item, "self_ref", f"#/item/{idx}"))
        meta_attrs = f'data-page="{pno}" data-label="{html.escape(label)}" data-ref="{ref_attr}"'

        if orphan_group is not None:
            text = _text_html(item)
            if text:
                _append_block(pno, f'<p class="doc-paragraph" {meta_attrs}>{text}</p>')
            continue

        if label == "caption":
            # Captions are already rendered with their parent table/figure when linked;
            # keep standalone captions as subtle figcaption-like paragraphs.
            text = _text_html(item)
            if text:
                _append_block(pno, f'<p class="doc-caption" {meta_attrs}>{text}</p>')
            continue

        if isinstance(item, TitleItem) or label == "title":
            text = _text_html(item)
            if text:
                heading_counter += 1
                _append_block(pno, f'<h2 id="sec-{heading_counter}" class="doc-title" {meta_attrs}>{text}</h2>')
        elif isinstance(item, SectionHeaderItem) or label == "section_header":
            text = _text_html(item)
            if text:
                heading_counter += 1
                heading_level = max(2, min(6, int(getattr(item, "level", level) or 1) + 1))
                _append_block(
                    pno,
                    f'<h{heading_level} id="sec-{heading_counter}" class="doc-heading" {meta_attrs}>{text}</h{heading_level}>',
                )
        elif isinstance(item, FormulaItem) or label == "formula":
            formula = _clean_latex_formula(_safe_text(getattr(item, "text", "")))
            if formula:
                _append_block(
                    pno,
                    f'<div class="doc-formula" {meta_attrs}>\\[{html.escape(formula)}\\]</div>',
                )
        elif isinstance(item, CodeItem) or label == "code":
            code_text = _safe_text(getattr(item, "text", ""))
            lang = _safe_text(getattr(item, "code_language", ""))
            lang_class = f' class="language-{html.escape(lang.lower())}"' if lang else ""
            code_label = f"{lang} code block" if lang else "Code block"
            _append_block(
                pno,
                f'<pre class="doc-code" tabindex="0" role="region" aria-label="{html.escape(code_label)}" {meta_attrs}><code{lang_class}>{html.escape(code_text)}</code></pre>',
            )
        elif isinstance(item, ListItem) or label == "list_item":
            text = _text_html(item)
            enumerated = bool(getattr(item, "enumerated", False))
            list_tag = "ol" if enumerated else "ul"
            if text:
                _append_block(
                    pno,
                    f'<li {meta_attrs}>{text}</li>',
                    is_list_item=True,
                    list_tag=list_tag,
                )
        elif isinstance(item, TableItem) or label == "table":
            table_counter += 1
            table_html = _render_table_html(item, doc, table_num=table_counter)
            _append_block(pno, f'<div class="doc-block-table" {meta_attrs}>{table_html}</div>')
        elif isinstance(item, PictureItem) or label == "picture":
            ref = getattr(item, "self_ref", "")
            fig_meta = figures_by_ref.get(ref, {})
            caption = fig_meta.get("caption") or ""
            alt_meta = fig_meta.get("alt") or ""
            description = fig_meta.get("description") or ""
            classification = fig_meta.get("classification") or ""
            chart_table_html = fig_meta.get("chart_table_html") or ""
            width = int(fig_meta.get("width") or 0)
            height = int(fig_meta.get("height") or 0)

            # Also check PictureItem.meta directly if figures_by_ref was empty (e.g. unit tests)
            pic_meta_obj = getattr(item, "meta", None)
            if pic_meta_obj is not None:
                if not alt_meta and getattr(pic_meta_obj, "summary", None):
                    alt_meta = _safe_text(getattr(pic_meta_obj.summary, "text", ""))
                if not description and getattr(pic_meta_obj, "description", None):
                    description = _safe_text(getattr(pic_meta_obj.description, "text", ""))
                if not chart_table_html and getattr(pic_meta_obj, "tabular_chart", None) and getattr(pic_meta_obj.tabular_chart, "chart_data", None):
                    chart_table_html = _render_table_data_html(
                        pic_meta_obj.tabular_chart.chart_data,
                        caption=_safe_text(getattr(pic_meta_obj.tabular_chart, "title", "")) or "Chart data",
                        region_label="Extracted chart data",
                    )

            alt = alt_meta or caption or description or (
                f"Figure ({classification}) on page {pno}" if classification else f"Figure on page {pno}"
            )
            src = fig_meta.get("url")
            if embed_figure_data_uris:
                try:
                    pil = item.get_image(doc)
                    if pil is not None:
                        buf = BytesIO()
                        pil.save(buf, format="PNG")
                        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                        src = f"data:image/png;base64,{b64}"
                    elif fig_meta.get("file_path") and Path(fig_meta["file_path"]).is_file():
                        raw_bytes = Path(fig_meta["file_path"]).read_bytes()
                        b64 = base64.b64encode(raw_bytes).decode("ascii")
                        src = f"data:image/png;base64,{b64}"
                except Exception:
                    pass

            dim_attrs = f' width="{width}" height="{height}"' if (width > 0 and height > 0) else ""
            cap_html = f"<figcaption>{_inline_dollars_to_mathjax_html(caption)}</figcaption>" if caption else ""
            details_parts: list[str] = []
            if description and description.strip() != caption.strip():
                details_parts.append(
                    '<details class="doc-figure-details">'
                    "<summary>Visual description</summary>"
                    f'<div class="doc-figure-longdesc"><p>{_inline_dollars_to_mathjax_html(description)}</p></div>'
                    "</details>"
                )
            if chart_table_html:
                details_parts.append(
                    '<details class="doc-figure-details">'
                    "<summary>Accessible data table</summary>"
                    f'<div class="doc-figure-datatable">{chart_table_html}</div>'
                    "</details>"
                )
            extras_html = "".join(details_parts)

            if src:
                _append_block(
                    pno,
                    f'<figure class="doc-figure" {meta_attrs}><img src="{html.escape(src)}" alt="{html.escape(alt)}"{dim_attrs} loading="lazy">{cap_html}{extras_html}</figure>',
                )
            else:
                placeholder_box = (
                    f'<div class="doc-figure-missing" role="img" aria-label="{html.escape(alt)}">'
                    f"{html.escape(alt)}</div>"
                )
                _append_block(
                    pno,
                    f'<figure class="doc-figure doc-figure-placeholder" {meta_attrs}>{placeholder_box}{cap_html}{extras_html}</figure>',
                )
        elif isinstance(item, TextItem):
            text = _text_html(item)
            if not text:
                continue
            css_cls = "doc-footnote" if label in ("footnote", "page_footer", "page_header") else "doc-paragraph"
            _append_block(pno, f'<p class="{css_cls}" {meta_attrs}>{text}</p>')

    _close_all_list()
    for pno in list(list_open_page.keys()):
        _close_page_list(pno)

    full_body = "\n".join(all_blocks)
    per_page_html = {pno: "\n".join(blocks) for pno, blocks in sorted(page_blocks.items())}
    return full_body, per_page_html


def _build_reader_toc_html(body_html: str) -> str:
    """Build a semantic <nav> Table of Contents when 2+ section headings exist."""
    matches = re.findall(r'<h([2-4])\s+id="(sec-\d+)"[^>]*>([\s\S]*?)</h\1>', body_html)
    if len(matches) < 2:
        return ""
    items: list[str] = []
    for lvl_str, sec_id, inner_html in matches:
        clean_label = re.sub(r"<[^>]+>", "", inner_html).strip()
        if not clean_label:
            continue
        indent_cls = f' class="toc-lvl-{lvl_str}"'
        items.append(f'<li{indent_cls}><a href="#{html.escape(sec_id, quote=True)}">{clean_label}</a></li>')
    if len(items) < 2:
        return ""
    return (
        '<nav class="doc-toc" aria-label="Table of contents">'
        '<details open><summary>Contents</summary>'
        f'<ol>{"".join(items)}</ol>'
        "</details></nav>"
    )


def wrap_standalone_accessible_html(
    title: str,
    body_html: str,
    *,
    pipeline_label: str = "Docling v2",
) -> str:
    """Wrap an accessible MathJax HTML body into a standalone WCAG 2.2 AA STEM Reader."""
    safe_title = html.escape(title)
    safe_pipe = html.escape(pipeline_label)
    toc_html = _build_reader_toc_html(body_html)
    has_fig_details = "doc-figure-details" in body_html
    has_sol_details = "study-solution-details" in body_html
    if has_fig_details and has_sol_details:
        expand_label = "Expand solutions &amp; descriptions"
        collapse_label = "Collapse solutions &amp; descriptions"
    elif has_sol_details:
        expand_label = "Expand all solutions"
        collapse_label = "Collapse all solutions"
    else:
        expand_label = "Expand descriptions"
        collapse_label = "Collapse descriptions"
    expand_btn_html = (
        '<button type="button" id="rd-expand-figs" class="rd-btn" aria-pressed="false">'
        f"{expand_label}</button>"
        if (has_fig_details or has_sol_details)
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_title} — Accessible STEM Reader</title>
  <script>
    window.MathJax = {{
      tex: {{
        inlineMath: [['\\\\(', '\\\\)'], ['$', '$']],
        displayMath: [['\\\\[', '\\\\]'], ['$$', '$$']],
        processEscapes: true
      }},
      options: {{
        enableMenu: true,
        enableAssistiveMml: true
      }}
    }};
  </script>
  <script defer src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-mml-chtml.js"></script>
  <style>
    :root {{
      color-scheme: light dark;
      --bg: #ffffff;
      --fg: #141821;
      --muted: #4b5565;
      --border: #cbd5e1;
      --surface: #f5f7fa;
      --accent: #1d4ed8;
      --accent-fg: #ffffff;
      --reader-font: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }}
    @media (prefers-color-scheme: dark) {{
      :root:not([data-reader-theme="light"]):not([data-reader-theme="hc"]) {{
        --bg: #111318;
        --fg: #eef2f8;
        --muted: #a6b0c3;
        --border: #333c4e;
        --surface: #1a1f2b;
        --accent: #60a5fa;
        --accent-fg: #0b1120;
      }}
    }}
    :root[data-reader-theme="light"] {{
      color-scheme: light;
    }}
    :root[data-reader-theme="dark"] {{
      color-scheme: dark;
      --bg: #111318;
      --fg: #eef2f8;
      --muted: #a6b0c3;
      --border: #333c4e;
      --surface: #1a1f2b;
      --accent: #60a5fa;
      --accent-fg: #0b1120;
    }}
    :root[data-reader-theme="hc"] {{
      color-scheme: dark;
      --bg: #000000;
      --fg: #ffffff;
      --muted: #facc15;
      --border: #ffffff;
      --surface: #0a0a0a;
      --accent: #fde047;
      --accent-fg: #000000;
    }}
    :root[data-reader-font="serif"] {{
      --reader-font: Charter, "Iowan Old Style", "Sitka Text", Palatino, Georgia, serif;
    }}
    :root[data-reader-font="wide"] {{
      --reader-font: Verdana, Tahoma, "Trebuchet MS", system-ui, sans-serif;
    }}
    :root[data-reader-spacing="wide"] body {{
      line-height: 1.8;
      letter-spacing: 0.12em;
      word-spacing: 0.16em;
    }}
    :root[data-reader-spacing="wide"] article p {{
      margin-bottom: 2em;
    }}
    .skip-link:where(:not(:focus, :active)) {{
      position: absolute !important;
      clip-path: inset(50%) !important;
      overflow: hidden !important;
      width: 1px !important;
      height: 1px !important;
      margin: -1px !important;
      padding: 0 !important;
      border: 0 !important;
      white-space: nowrap !important;
    }}
    .skip-link:focus {{
      position: fixed;
      top: 0.75rem;
      left: 0.75rem;
      z-index: 100;
      padding: 0.5rem 0.9rem;
      border-radius: 6px;
      background: var(--accent);
      color: var(--accent-fg);
      font-weight: 600;
      text-decoration: none;
    }}
    :where(a:any-link, button, select, summary, [tabindex]):focus-visible {{
      outline: 3px solid var(--accent);
      outline-offset: 2px;
    }}
    body {{
      margin: 0;
      padding: 1rem 1.25rem 4rem;
      background: var(--bg);
      color: var(--fg);
      font-family: var(--reader-font);
      font-size: 1rem;
      line-height: 1.7;
      overflow-wrap: break-word;
    }}
    .reader-toolbar {{
      max-width: 52rem;
      margin: 0 auto 1.25rem;
      padding: 0.55rem 0.85rem;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.6rem 0.9rem;
      font-size: 0.875rem;
    }}
    .rd-group {{
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
    }}
    .rd-group label {{
      font-weight: 600;
      color: var(--muted);
    }}
    .reader-toolbar select,
    .rd-btn {{
      min-block-size: 2rem;
      padding: 0.25rem 0.6rem;
      border: 1px solid var(--border);
      border-radius: 6px;
      background: var(--bg);
      color: var(--fg);
      font: inherit;
      cursor: pointer;
    }}
    .rd-btn[aria-pressed="true"] {{
      border-color: var(--accent);
      background: var(--accent);
      color: var(--accent-fg);
      font-weight: 600;
    }}
    main {{
      max-width: 52rem;
      margin: 0 auto;
    }}
    article {{
      max-width: 65ch;
    }}
    article p {{
      text-wrap: pretty;
    }}
    h1, h2, h3, h4, h5, h6 {{
      text-wrap: balance;
      line-height: 1.25;
    }}
    header.doc-meta {{
      border-bottom: 1px solid var(--border);
      margin-bottom: 1.5rem;
      padding-bottom: 0.75rem;
    }}
    header.doc-meta h1 {{
      margin: 0 0 0.25rem;
      font-size: clamp(1.45rem, 1.2rem + 1.2vw, 2rem);
    }}
    header.doc-meta p {{
      margin: 0;
      color: var(--muted);
      font-size: 0.9rem;
    }}
    .doc-toc {{
      margin: 0 0 1.5rem;
      padding: 0.65rem 0.9rem;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      max-width: 65ch;
    }}
    .doc-toc summary {{
      cursor: pointer;
      font-weight: 700;
    }}
    .doc-toc ol {{
      margin: 0.5rem 0 0;
      padding-inline-start: 1.35rem;
    }}
    .doc-toc .toc-lvl-3 {{
      margin-inline-start: 1rem;
    }}
    .doc-toc .toc-lvl-4 {{
      margin-inline-start: 2rem;
    }}
    .doc-toc a {{
      color: var(--accent);
      text-decoration: none;
    }}
    .doc-toc a:hover {{
      text-decoration: underline;
    }}
    .doc-formula {{
      overflow-x: auto;
      margin: 1rem 0;
      padding: 0.5rem 0.75rem;
      background: var(--surface);
      border-left: 3px solid var(--accent);
      border-radius: 0 6px 6px 0;
    }}
    .doc-code {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 0.85rem 1rem;
      overflow-x: auto;
      font-size: 0.9rem;
    }}
    .doc-table-wrap {{
      overflow-x: auto;
      margin: 1.25rem 0;
    }}
    table {{
      border-collapse: collapse;
      width: 100%;
    }}
    th, td {{
      border: 1px solid var(--border);
      padding: 0.5rem 0.65rem;
      text-align: left;
      vertical-align: top;
    }}
    th {{
      background: var(--surface);
      font-weight: 600;
    }}
    figure.doc-figure {{
      margin: 1.5rem 0;
      padding: 0.75rem;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      text-align: center;
    }}
    figure.doc-figure img {{
      max-width: 100%;
      height: auto;
      border-radius: 4px;
    }}
    figcaption {{
      margin-top: 0.5rem;
      color: var(--muted);
      font-size: 0.9rem;
    }}
    .doc-figure-details {{
      margin-top: 0.65rem;
      text-align: left;
      border-top: 1px solid var(--border);
      padding-top: 0.5rem;
      font-size: 0.92rem;
    }}
    .doc-figure-details summary {{
      cursor: pointer;
      font-weight: 600;
      color: var(--accent);
      padding: 0.2rem 0;
    }}
    .doc-figure-longdesc p {{
      margin: 0.45rem 0 0;
    }}
    .study-solution-details {{
      margin: 0.85rem 0 1.35rem;
      padding: 0.65rem 0.9rem;
      background: var(--surface);
      border: 1px solid var(--border);
      border-left: 3px solid var(--accent);
      border-radius: 6px;
    }}
    .study-solution-details > summary {{
      cursor: pointer;
      font-weight: 700;
      color: var(--accent);
    }}
    .study-solution-body {{
      margin-top: 0.6rem;
      padding-top: 0.55rem;
      border-top: 1px solid var(--border);
    }}
    .study-cite-ref {{
      font-size: 0.82em;
      color: var(--muted);
      font-weight: 600;
    }}
    .doc-footnote {{
      color: var(--muted);
      font-size: 0.875rem;
    }}
    @media (forced-colors: active) {{
      .reader-toolbar, .doc-toc, figure.doc-figure, .doc-code, th, td {{
        border: 1px solid CanvasText;
      }}
      .rd-btn[aria-pressed="true"] {{
        outline: 2px solid Highlight;
      }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      * {{
        scroll-behavior: auto !important;
        transition: none !important;
      }}
    }}
    @media print {{
      .reader-toolbar, .skip-link {{
        display: none !important;
      }}
    }}
  </style>
</head>
<body>
  <a href="#main-content" class="skip-link">Skip to main content</a>
  <aside class="reader-toolbar" aria-label="Reader preferences">
    <div class="rd-group">
      <label for="rd-theme">Theme</label>
      <select id="rd-theme">
        <option value="auto">Auto</option>
        <option value="light">Light</option>
        <option value="dark">Dark</option>
        <option value="hc">High contrast</option>
      </select>
    </div>
    <div class="rd-group">
      <label for="rd-font">Font</label>
      <select id="rd-font">
        <option value="sans">Sans-serif</option>
        <option value="serif">Serif</option>
        <option value="wide">Wide (Dyslexia-friendly)</option>
      </select>
    </div>
    <div class="rd-group">
      <label for="rd-size">Text size</label>
      <select id="rd-size">
        <option value="100%">100%</option>
        <option value="115%">115%</option>
        <option value="130%">130%</option>
        <option value="150%">150%</option>
      </select>
    </div>
    <button type="button" id="rd-spacing" class="rd-btn" aria-pressed="false">WCAG text spacing</button>
    {expand_btn_html}
  </aside>
  <main>
    <header class="doc-meta">
      <h1 id="main-content" tabindex="-1">{safe_title}</h1>
      <p>Converted locally with {safe_pipe}</p>
    </header>
    {toc_html}
    <article>
      {body_html}
    </article>
  </main>
  <script>
    (() => {{
      const root = document.documentElement;
      const themeSel = document.getElementById('rd-theme');
      const fontSel = document.getElementById('rd-font');
      const sizeSel = document.getElementById('rd-size');
      const spaceBtn = document.getElementById('rd-spacing');
      const expandBtn = document.getElementById('rd-expand-figs');

      themeSel?.addEventListener('change', () => {{
        if (themeSel.value === 'auto') delete root.dataset.readerTheme;
        else root.dataset.readerTheme = themeSel.value;
      }});
      fontSel?.addEventListener('change', () => {{
        if (fontSel.value === 'sans') delete root.dataset.readerFont;
        else root.dataset.readerFont = fontSel.value;
      }});
      sizeSel?.addEventListener('change', () => {{
        root.style.fontSize = sizeSel.value;
      }});
      spaceBtn?.addEventListener('click', () => {{
        const next = spaceBtn.getAttribute('aria-pressed') !== 'true';
        spaceBtn.setAttribute('aria-pressed', String(next));
        if (next) root.dataset.readerSpacing = 'wide';
        else delete root.dataset.readerSpacing;
      }});
      expandBtn?.addEventListener('click', () => {{
        const next = expandBtn.getAttribute('aria-pressed') !== 'true';
        expandBtn.setAttribute('aria-pressed', String(next));
        expandBtn.innerHTML = next ? '{collapse_label}' : '{expand_label}';
        for (const d of document.querySelectorAll('details.doc-figure-details, details.study-solution-details')) {{
          d.open = next;
        }}
      }});
    }})();
  </script>
</body>
</html>
"""


def _escape_latex(text: str) -> str:
    """Escape plain prose for LaTeX while leaving existing inline $...$ intact."""
    parts = re.split(r"(\$\$[\s\S]*?\$\$|\$[^$\n]+?\$)", text)
    escaped_parts: list[str] = []
    replacements = [
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("~", r"\textasciitilde{}"),
        ("^", r"\textasciicircum{}"),
    ]
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            escaped_parts.append(part)
        else:
            out = part
            for old, new in replacements:
                out = out.replace(old, new)
            escaped_parts.append(out)
    return "".join(escaped_parts)


def export_to_latex(doc: DoclingDocument, title: str) -> str:
    """Generate a clean Overleaf-ready .tex document from DoclingDocument."""
    lines: list[str] = [
        r"\documentclass[11pt]{article}",
        r"\usepackage[utf8]{inputenc}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage[margin=1in]{geometry}",
        r"\usepackage{amsmath,amssymb,amsthm}",
        r"\usepackage{booktabs}",
        r"\usepackage{graphicx}",
        r"\usepackage{hyperref}",
        "",
        rf"\title{{{_escape_latex(title)}}}",
        r"\date{}",
        "",
        r"\begin{document}",
        r"\maketitle",
        "",
    ]

    in_list: str | None = None

    def _close_list() -> None:
        nonlocal in_list
        if in_list:
            lines.append(rf"\end{{{in_list}}}")
            lines.append("")
            in_list = None

    consumed_refs: set[str] = set()

    def _latex_text(node: Any) -> str:
        """LaTeX-escaped item text, or its inline group with $...$ math kept inline."""
        fragments, refs = inline_fragments(node, doc)
        if not fragments:
            return _escape_latex(_safe_text(getattr(node, "text", "")))
        consumed_refs.update(refs)
        return join_inline_fragments(fragments, _escape_latex, lambda m: f"${m}$")

    for item, level in doc.iterate_items():
        if getattr(item, "self_ref", None) in consumed_refs:
            continue
        orphan_group = inline_group_parent(item, doc)
        if orphan_group is not None:
            _close_list()
            text = _latex_text(orphan_group)
            if text:
                lines.append(text)
                lines.append("")
            continue
        label = _label_name(item)
        if isinstance(item, TitleItem) or label == "title":
            _close_list()
            text = _latex_text(item)
            if text:
                lines.append(rf"\section*{{{text}}}")
                lines.append("")
        elif isinstance(item, SectionHeaderItem) or label == "section_header":
            _close_list()
            text = _latex_text(item)
            if text:
                lvl = int(getattr(item, "level", level) or 1)
                cmd = "section" if lvl <= 1 else ("subsection" if lvl == 2 else "subsubsection")
                lines.append(rf"\{cmd}{{{text}}}")
                lines.append("")
        elif isinstance(item, FormulaItem) or label == "formula":
            _close_list()
            formula = _clean_latex_formula(_safe_text(getattr(item, "text", "")))
            if formula:
                lines.append(r"\[")
                lines.append(formula)
                lines.append(r"\]")
                lines.append("")
        elif isinstance(item, CodeItem) or label == "code":
            _close_list()
            code = _safe_text(getattr(item, "text", ""))
            lines.append(r"\begin{verbatim}")
            lines.append(code)
            lines.append(r"\end{verbatim}")
            lines.append("")
        elif isinstance(item, ListItem) or label == "list_item":
            text = _latex_text(item)
            env = "enumerate" if bool(getattr(item, "enumerated", False)) else "itemize"
            if in_list != env:
                _close_list()
                lines.append(rf"\begin{{{env}}}")
                in_list = env
            lines.append(rf"  \item {text}")
        elif isinstance(item, TableItem) or label == "table":
            _close_list()
            try:
                df = item.export_to_dataframe(doc=doc)
                cols = len(df.columns)
                col_spec = "l" * max(1, cols)
                lines.append(r"\begin{table}[ht]")
                lines.append(r"  \centering")
                lines.append(rf"  \begin{{tabular}}{{{col_spec}}}")
                lines.append(r"    \toprule")
                lines.append(
                    "    "
                    + " & ".join(_escape_latex(str(c)) for c in df.columns)
                    + r" \\"
                )
                lines.append(r"    \midrule")
                for _, row in df.iterrows():
                    lines.append(
                        "    "
                        + " & ".join(_escape_latex(str(v)) for v in row.tolist())
                        + r" \\"
                    )
                lines.append(r"    \bottomrule")
                lines.append(r"  \end{tabular}")
                cap = _safe_text(item.caption_text(doc))
                if cap:
                    lines.append(rf"  \caption{{{_escape_latex(cap)}}}")
                lines.append(r"\end{table}")
                lines.append("")
            except Exception:
                lines.append("% [Table export omitted]")
                lines.append("")
        elif isinstance(item, PictureItem) or label == "picture":
            _close_list()
            cap = ""
            try:
                cap = _safe_text(item.caption_text(doc))
            except Exception:
                cap = ""
            lines.append(r"% Figure placeholder (replace with extracted PNG from figures/)")
            lines.append(r"\begin{figure}[ht]")
            lines.append(r"  \centering")
            lines.append(r"  % \includegraphics[width=0.8\linewidth]{fig_001.png}")
            if cap:
                lines.append(rf"  \caption{{{_escape_latex(cap)}}}")
            lines.append(r"\end{figure}")
            lines.append("")
        elif isinstance(item, TextItem):
            _close_list()
            text = _latex_text(item)
            if text:
                lines.append(text)
                lines.append("")

    _close_list()
    lines.append(r"\end{document}")
    lines.append("")
    return "\n".join(lines)


def export_doclang_text(doc: DoclingDocument) -> str:
    """Export DocLang (with fallback to DocTags) from a DoclingDocument."""
    try:
        if hasattr(doc, "export_to_doclang"):
            out = doc.export_to_doclang()
            if out:
                return out
    except Exception:
        pass
    try:
        if hasattr(doc, "export_to_doctags"):
            return doc.export_to_doctags()
    except Exception:
        pass
    return ""


def export_native_html(doc: DoclingDocument, *, page_no: int | None = None) -> str:
    """Export Docling's native HTML with embedded images and MathML formulas."""
    return doc.export_to_html(
        image_mode=ImageRefMode.EMBEDDED,
        formula_to_mathml=True,
        page_no=page_no,
    )


def export_markdown(doc: DoclingDocument, *, page_no: int | None = None) -> str:
    """Export clean Markdown from a DoclingDocument."""
    return doc.export_to_markdown(
        image_mode=ImageRefMode.PLACEHOLDER,
        page_no=page_no,
    )
