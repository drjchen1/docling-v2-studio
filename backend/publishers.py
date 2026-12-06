"""Multi-format accessible publishers: EPUB 3.3 (native MathML) and Canvas/LMS sanitizer-safe HTML."""

from __future__ import annotations

import html
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

import latex2mathml.converter as latex2mathml_converter
from docling_core.types.doc import DoclingDocument, TableData
from docling_core.types.doc.document import (
    CodeItem,
    FormulaItem,
    ListItem,
    PictureItem,
    SectionHeaderItem,
    TableItem,
    TextItem,
    TitleItem,
)

from backend.accessibility import latex_to_spoken_plain_text
from backend.exporters import (
    _clean_latex_formula,
    _label_name,
    _safe_text,
    build_accessible_html_body,
    inline_fragments,
    inline_group_parent,
    join_inline_fragments,
)


_BARE_XML_AMP_RE = re.compile(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)")


def _prepare_latex_for_mathml(latex_str: str) -> str:
    """Normalize common LaTeX environments/commands so latex2mathml converts them cleanly."""
    expr = _clean_latex_formula(latex_str)
    # latex2mathml renders align* as a proper <mtable>, whereas aligned emits raw '&'
    expr = expr.replace(r"\begin{aligned}", r"\begin{align*}").replace(r"\end{aligned}", r"\end{align*}")
    expr = expr.replace(r"\begin{split}", r"\begin{align*}").replace(r"\end{split}", r"\end{align*}")
    expr = expr.replace(r"\bigl", "").replace(r"\bigr", "")
    expr = expr.replace(r"\Bigl", "").replace(r"\Bigr", "")
    return expr.strip()


def latex_to_mathml(latex_str: str, display: Literal["inline", "block"] = "inline") -> str:
    """Convert a LaTeX expression to valid W3C MathML XML with spoken alttext fallback."""
    cleaned = _prepare_latex_for_mathml(latex_str)
    if not cleaned:
        return ""
    alt_plain = html.escape(latex_to_spoken_plain_text(cleaned) or cleaned, quote=True)
    try:
        mml = latex2mathml_converter.convert(cleaned, display=display)
        mml = _BARE_XML_AMP_RE.sub("&amp;", mml)
        mml = re.sub(
            r"^<math\b",
            f'<math alttext="{alt_plain}"',
            mml,
            count=1,
        )
        ET.fromstring(mml)
        return mml
    except Exception:
        escaped = html.escape(cleaned)
        return (
            f'<math xmlns="http://www.w3.org/1998/Math/MathML" display="{display}" alttext="{alt_plain}">'
            f"<mtext>{escaped}</mtext></math>"
        )


def _inline_text_to_xhtml_mathml(text: str) -> tuple[str, bool]:
    """Escape prose for XHTML while converting inline $...$ or \\(...\\) into native MathML."""
    if not text:
        return "", False
    token_re = re.compile(r"(\$[^$\n]+?\$|\\\([\s\S]*?\\\))")
    parts = token_re.split(text)
    out: list[str] = []
    has_math = False
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            inner = part[2:-2].strip() if part.startswith(r"\(") else part[1:-1].strip()
            if inner:
                has_math = True
                out.append(latex_to_mathml(inner, display="inline"))
        else:
            out.append(html.escape(part))
    return "".join(out), has_math


def _render_xhtml_table_data(tdata: TableData | None, caption: str = "") -> tuple[str, bool]:
    """Render strict XHTML table markup with MathML support for EPUB 3."""
    grid = getattr(tdata, "grid", None) if tdata is not None else None
    if not grid:
        return "", False

    used_math = False
    parts = ['<div class="table-wrap"><table>']
    if caption:
        cap_xhtml, m_cap = _inline_text_to_xhtml_mathml(caption)
        used_math = used_math or m_cap
        parts.append(f"<caption>{cap_xhtml}</caption>")

    header_rows = []
    body_rows = []
    for row in grid:
        if row and all(getattr(cell, "column_header", False) for cell in row):
            header_rows.append(row)
        else:
            body_rows.append(row)

    def _row_xhtml(row: list[Any], is_header_row: bool) -> str:
        nonlocal used_math
        cells_xhtml: list[str] = []
        seen: set[tuple[int, int]] = set()
        for cell in row:
            r0 = int(getattr(cell, "start_row_offset_idx", 0) or 0)
            c0 = int(getattr(cell, "start_col_offset_idx", 0) or 0)
            if (r0, c0) in seen:
                continue
            seen.add((r0, c0))
            rs = int(getattr(cell, "row_span", 1) or 1)
            cs = int(getattr(cell, "col_span", 1) or 1)
            is_col_hdr = is_header_row or bool(getattr(cell, "column_header", False))
            is_row_hdr = bool(getattr(cell, "row_header", False))
            tag = "th" if (is_col_hdr or is_row_hdr) else "td"
            attrs: list[str] = []
            if tag == "th":
                attrs.append(f'scope="{"col" if is_col_hdr else "row"}"')
            if rs > 1:
                attrs.append(f'rowspan="{rs}"')
            if cs > 1:
                attrs.append(f'colspan="{cs}"')
            attr_str = (" " + " ".join(attrs)) if attrs else ""
            cell_xhtml, m_cell = _inline_text_to_xhtml_mathml(_safe_text(getattr(cell, "text", "")))
            used_math = used_math or m_cell
            cells_xhtml.append(f"<{tag}{attr_str}>{cell_xhtml}</{tag}>")
        return f"<tr>{''.join(cells_xhtml)}</tr>"

    if header_rows:
        parts.append("<thead>" + "".join(_row_xhtml(r, True) for r in header_rows) + "</thead>")
    if body_rows:
        parts.append("<tbody>" + "".join(_row_xhtml(r, False) for r in body_rows) + "</tbody>")
    parts.append("</table></div>")
    return "".join(parts), used_math


_EPUB_CSS = """\
:root {
  color-scheme: light dark;
}
body {
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, Georgia, serif;
  line-height: 1.65;
  margin: 0;
  padding: 1rem 1.25rem 2.5rem;
  color: #141821;
  background: #ffffff;
  overflow-wrap: break-word;
}
@media (prefers-color-scheme: dark) {
  body {
    color: #eef2f8;
    background: #12151c;
  }
  figure, pre, th {
    background: #1c2230 !important;
    border-color: #343d52 !important;
  }
  td, th, details {
    border-color: #343d52 !important;
  }
}
main {
  max-width: 65ch;
  margin: 0 auto;
}
header.doc-header {
  border-bottom: 1px solid #cbd5e1;
  margin-bottom: 1.5rem;
  padding-bottom: 0.75rem;
}
h1, h2, h3, h4, h5, h6 {
  line-height: 1.25;
  margin-top: 1.5rem;
  margin-bottom: 0.5rem;
}
header.doc-header h1 {
  margin-top: 0;
  font-size: 1.6rem;
}
.doc-meta-line {
  margin: 0.25rem 0 0;
  font-size: 0.9rem;
  opacity: 0.8;
}
.math-block {
  margin: 1rem 0;
  padding: 0.5rem 0.75rem;
  overflow-x: auto;
  border-left: 3px solid #4f46e5;
}
pre.code-block {
  padding: 0.75rem 1rem;
  background: #f5f7fa;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  overflow-x: auto;
  font-size: 0.9rem;
}
.table-wrap {
  overflow-x: auto;
  margin: 1.15rem 0;
}
table {
  width: 100%;
  border-collapse: collapse;
}
th, td {
  border: 1px solid #cbd5e1;
  padding: 0.45rem 0.65rem;
  text-align: left;
  vertical-align: top;
}
th {
  background: #f5f7fa;
  font-weight: 600;
}
figure.epub-figure {
  margin: 1.35rem 0;
  padding: 0.75rem;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #f8fafc;
  text-align: center;
}
figure.epub-figure img {
  max-width: 100%;
  height: auto;
}
figcaption {
  margin-top: 0.5rem;
  font-size: 0.9rem;
}
details.fig-details {
  margin-top: 0.6rem;
  padding-top: 0.45rem;
  border-top: 1px solid #cbd5e1;
  text-align: left;
  font-size: 0.92rem;
}
details.fig-details summary {
  font-weight: 600;
  cursor: pointer;
}
@media (forced-colors: active) {
  figure.epub-figure, pre.code-block, th, td {
    border: 1px solid CanvasText;
  }
}
"""


def export_to_epub3(
    doc: DoclingDocument,
    figures_by_ref: dict[str, dict[str, Any]],
    *,
    title: str,
    pipeline_label: str = "Docling v2 Studio",
    lang: str = "en",
) -> bytes:
    """Build a valid, reflowable EPUB 3.3 eBook with native MathML, TOC, and EPUB Accessibility 1.1 metadata."""
    book_uuid = f"urn:uuid:{uuid.uuid4()}"
    modified_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    safe_title = html.escape(title or "Converted Notes")
    safe_lang = html.escape(lang or "en")

    table_group_refs: set[str] = set()
    for tbl in doc.tables:
        for cell in tbl.data.table_cells:
            cref = getattr(getattr(cell, "ref", None), "cref", None)
            if cref:
                table_group_refs.add(cref)

    consumed_refs: set[str] = set()
    has_mathml = False
    toc_entries: list[tuple[str, str]] = []
    image_assets: list[tuple[str, str, bytes]] = []  # (manifest_id, rel_href, png_bytes)
    body_blocks: list[str] = []
    open_list_tag: str | None = None
    sec_counter = 0

    def _close_list() -> None:
        nonlocal open_list_tag
        if open_list_tag:
            body_blocks.append(f"</{open_list_tag}>")
            open_list_tag = None

    def _item_xhtml(node: Any) -> str:
        nonlocal has_mathml
        fragments, refs = inline_fragments(node, doc)
        if not fragments:
            rendered, used = _inline_text_to_xhtml_mathml(_safe_text(getattr(node, "text", "")))
            has_mathml = has_mathml or used
            return rendered
        consumed_refs.update(refs)

        def _render_math(m: str) -> str:
            nonlocal has_mathml
            has_mathml = True
            return latex_to_mathml(m, display="inline")

        return join_inline_fragments(fragments, html.escape, _render_math)

    prev_h = 1
    for item, level in doc.iterate_items():
        if getattr(getattr(item, "parent", None), "cref", None) in table_group_refs:
            continue
        if getattr(item, "self_ref", None) in consumed_refs:
            continue
        orphan = inline_group_parent(item, doc)
        if orphan is not None:
            item = orphan
        label = _label_name(item)

        if orphan is not None:
            _close_list()
            txt = _item_xhtml(item)
            if txt:
                body_blocks.append(f"<p>{txt}</p>")
            continue

        if label == "caption":
            _close_list()
            txt = _item_xhtml(item)
            if txt:
                body_blocks.append(f'<p class="caption-note">{txt}</p>')
            continue

        if isinstance(item, (TitleItem, SectionHeaderItem)) or label in ("title", "section_header"):
            _close_list()
            txt_xhtml = _item_xhtml(item)
            plain_heading = latex_to_spoken_plain_text(_safe_text(getattr(item, "text", ""))) or f"Section {sec_counter + 1}"
            if txt_xhtml:
                sec_counter += 1
                sec_id = f"sec-{sec_counter}"
                raw_h = 2 if isinstance(item, TitleItem) or label == "title" else max(2, min(6, int(getattr(item, "level", level) or 1) + 1))
                # Guarantee sequential heading hierarchy inside EPUB
                h_lvl = min(raw_h, prev_h + 1)
                prev_h = h_lvl
                body_blocks.append(f'<h{h_lvl} id="{sec_id}">{txt_xhtml}</h{h_lvl}>')
                if h_lvl <= 3:
                    toc_entries.append((sec_id, plain_heading))
        elif isinstance(item, FormulaItem) or label == "formula":
            _close_list()
            formula = _clean_latex_formula(_safe_text(getattr(item, "text", "")))
            if formula:
                has_mathml = True
                mml = latex_to_mathml(formula, display="block")
                body_blocks.append(f'<div class="math-block">{mml}</div>')
        elif isinstance(item, CodeItem) or label == "code":
            _close_list()
            code_text = _safe_text(getattr(item, "text", ""))
            body_blocks.append(f'<pre class="code-block"><code>{html.escape(code_text)}</code></pre>')
        elif isinstance(item, ListItem) or label == "list_item":
            txt = _item_xhtml(item)
            tag = "ol" if bool(getattr(item, "enumerated", False)) else "ul"
            if txt:
                if open_list_tag != tag:
                    _close_list()
                    body_blocks.append(f"<{tag}>")
                    open_list_tag = tag
                body_blocks.append(f"<li>{txt}</li>")
        elif isinstance(item, TableItem) or label == "table":
            _close_list()
            cap = ""
            try:
                cap = _safe_text(item.caption_text(doc))
            except Exception:
                cap = ""
            tbl_xhtml, used = _render_xhtml_table_data(getattr(item, "data", None), caption=cap)
            has_mathml = has_mathml or used
            if tbl_xhtml:
                body_blocks.append(tbl_xhtml)
        elif isinstance(item, PictureItem) or label == "picture":
            _close_list()
            ref = getattr(item, "self_ref", "")
            fig_meta = figures_by_ref.get(ref, {})
            caption = fig_meta.get("caption") or ""
            alt_meta = fig_meta.get("alt") or ""
            description = fig_meta.get("description") or ""
            pic_meta_obj = getattr(item, "meta", None)
            if pic_meta_obj is not None:
                if not alt_meta and getattr(pic_meta_obj, "summary", None):
                    alt_meta = _safe_text(getattr(pic_meta_obj.summary, "text", ""))
                if not description and getattr(pic_meta_obj, "description", None):
                    description = _safe_text(getattr(pic_meta_obj.description, "text", ""))

            alt = latex_to_spoken_plain_text(alt_meta or caption or description) or "Figure"

            png_bytes: bytes | None = None
            try:
                pil = item.get_image(doc)
                if pil is not None:
                    buf_im = BytesIO()
                    pil.save(buf_im, format="PNG")
                    png_bytes = buf_im.getvalue()
                elif fig_meta.get("file_path") and Path(fig_meta["file_path"]).is_file():
                    png_bytes = Path(fig_meta["file_path"]).read_bytes()
            except Exception:
                png_bytes = None

            img_tag = ""
            if png_bytes:
                img_idx = len(image_assets) + 1
                rel_href = f"images/fig_{img_idx:03d}.png"
                image_assets.append((f"img-{img_idx:03d}", rel_href, png_bytes))
                img_tag = f'<img src="{rel_href}" alt="{html.escape(alt, quote=True)}" />'
            else:
                img_tag = f'<p role="img" aria-label="{html.escape(alt, quote=True)}">[{html.escape(alt)}]</p>'

            cap_xhtml = ""
            if caption:
                c_inner, m_used = _inline_text_to_xhtml_mathml(caption)
                has_mathml = has_mathml or m_used
                cap_xhtml = f"<figcaption>{c_inner}</figcaption>"

            details_list: list[str] = []
            if description and description.strip() != caption.strip():
                d_inner, m_used = _inline_text_to_xhtml_mathml(description)
                has_mathml = has_mathml or m_used
                details_list.append(
                    f'<details class="fig-details"><summary>Visual description</summary><p>{d_inner}</p></details>'
                )
            if pic_meta_obj and getattr(pic_meta_obj, "tabular_chart", None) and getattr(pic_meta_obj.tabular_chart, "chart_data", None):
                c_tbl, m_used = _render_xhtml_table_data(
                    pic_meta_obj.tabular_chart.chart_data,
                    caption=_safe_text(getattr(pic_meta_obj.tabular_chart, "title", "")) or "Chart data",
                )
                has_mathml = has_mathml or m_used
                if c_tbl:
                    details_list.append(
                        f'<details class="fig-details"><summary>Accessible data table</summary>{c_tbl}</details>'
                    )

            body_blocks.append(
                f'<figure class="epub-figure">{img_tag}{cap_xhtml}{"".join(details_list)}</figure>'
            )
        elif isinstance(item, TextItem):
            _close_list()
            txt = _item_xhtml(item)
            if txt:
                body_blocks.append(f"<p>{txt}</p>")

    _close_list()

    if not toc_entries:
        toc_entries.append(("doc-top", title or "Notes"))

    content_body = "\n      ".join(body_blocks) if body_blocks else "<p>(Empty document)</p>"
    content_xhtml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{safe_lang}" lang="{safe_lang}">
<head>
  <meta charset="utf-8" />
  <title>{safe_title}</title>
  <link rel="stylesheet" type="text/css" href="styles/ebook.css" />
</head>
<body>
  <main epub:type="bodymatter">
    <header class="doc-header">
      <h1 id="doc-top">{safe_title}</h1>
      <p class="doc-meta-line">Accessible EPUB 3 · {html.escape(pipeline_label)}</p>
    </header>
    <article>
      {content_body}
    </article>
  </main>
</body>
</html>
"""

    toc_items_xhtml = "\n        ".join(
        f'<li><a href="content.xhtml#{html.escape(sec_id, quote=True)}">{html.escape(sec_lbl)}</a></li>'
        for sec_id, sec_lbl in toc_entries
    )
    nav_xhtml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{safe_lang}" lang="{safe_lang}">
<head>
  <meta charset="utf-8" />
  <title>Table of Contents — {safe_title}</title>
  <link rel="stylesheet" type="text/css" href="styles/ebook.css" />
</head>
<body>
  <nav epub:type="toc" id="toc" aria-label="Table of contents">
    <h1>Table of Contents</h1>
    <ol>
        {toc_items_xhtml}
    </ol>
  </nav>
  <nav epub:type="landmarks" hidden="hidden" aria-label="Landmarks">
    <ol>
      <li><a epub:type="toc" href="#toc">Table of Contents</a></li>
      <li><a epub:type="bodymatter" href="content.xhtml#doc-top">Start of Content</a></li>
    </ol>
  </nav>
</body>
</html>
"""

    content_props = ' properties="mathml"' if has_mathml else ""
    img_manifest_lines = "\n    ".join(
        f'<item id="{img_id}" href="{rel_href}" media-type="image/png" />'
        for img_id, rel_href, _ in image_assets
    )
    a11y_features = ["structuralNavigation", "alternativeText", "longDescription", "tableOfContents", "unlocked"]
    if has_mathml:
        a11y_features.append("MathML")
    feature_metas = "\n    ".join(
        f'<meta property="schema:accessibilityFeature">{feat}</meta>' for feat in a11y_features
    )

    package_opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id" xml:lang="{safe_lang}">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="book-id">{book_uuid}</dc:identifier>
    <dc:title>{safe_title}</dc:title>
    <dc:language>{safe_lang}</dc:language>
    <dc:creator>{html.escape(pipeline_label)}</dc:creator>
    <meta property="dcterms:modified">{modified_iso}</meta>
    <meta property="schema:accessMode">textual</meta>
    <meta property="schema:accessMode">visual</meta>
    <meta property="schema:accessModeSufficient">textual</meta>
    {feature_metas}
    <meta property="schema:accessibilityHazard">none</meta>
    <meta property="schema:accessibilitySummary">WCAG 2.2 AA structured STEM notes with native MathML equations, navigable heading hierarchy, plain-text figure alt attributes, and expandable visual descriptions.</meta>
  </metadata>
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav" />
    <item id="css" href="styles/ebook.css" media-type="text/css" />
    <item id="content" href="content.xhtml" media-type="application/xhtml+xml"{content_props} />
    {img_manifest_lines}
  </manifest>
  <spine>
    <itemref idref="content" />
  </spine>
</package>
"""

    container_xml = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="EPUB/package.opf" media-type="application/oebps-package+xml" />
  </rootfiles>
</container>
"""

    out_buf = BytesIO()
    with zipfile.ZipFile(out_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        # OCF 3.3 spec: 'mimetype' MUST be first entry and stored uncompressed with no extra fields
        mime_info = zipfile.ZipInfo("mimetype")
        mime_info.compress_type = zipfile.ZIP_STORED
        zf.writestr(mime_info, b"application/epub+zip")

        zf.writestr("META-INF/container.xml", container_xml.encode("utf-8"))
        zf.writestr("EPUB/package.opf", package_opf.encode("utf-8"))
        zf.writestr("EPUB/nav.xhtml", nav_xhtml.encode("utf-8"))
        zf.writestr("EPUB/styles/ebook.css", _EPUB_CSS.encode("utf-8"))
        zf.writestr("EPUB/content.xhtml", content_xhtml.encode("utf-8"))
        for _, rel_href, png_bytes in image_assets:
            zf.writestr(f"EPUB/{rel_href}", png_bytes)

    return out_buf.getvalue()


def export_to_lms_html(
    doc: DoclingDocument,
    figures_by_ref: dict[str, dict[str, Any]],
    *,
    title: str,
) -> str:
    """Generate an inline-styled, sanitizer-safe HTML snippet for Canvas, Brightspace, and Moodle.

    LMS Rich Content Editors strip <head>, <style>, <script>, and custom data-* attributes,
    while natively rendering inline styles, semantic headings/tables/details, and \\(...\\) / \\[...\\] MathJax.
    """
    body_html, _ = build_accessible_html_body(doc, figures_by_ref, embed_figure_data_uris=True)

    # Strip internal Studio data-* attributes that LMS sanitizers discard
    cleaned = re.sub(r'\s+data-(?:page|label|ref)="[^"]*"', "", body_html)

    # Apply Canvas/Brightspace-safe inline styles onto semantic elements
    tag_class_styles = [
        ("h2", "doc-title", "margin:1.25rem 0 0.5rem;font-size:1.4rem;line-height:1.3;color:#0f172a;"),
        ("h2", "doc-heading", "margin:1.35rem 0 0.5rem;font-size:1.3rem;line-height:1.3;color:#0f172a;"),
        ("h3", "doc-heading", "margin:1.2rem 0 0.45rem;font-size:1.15rem;line-height:1.3;color:#0f172a;"),
        ("h4", "doc-heading", "margin:1.1rem 0 0.4rem;font-size:1.05rem;line-height:1.3;color:#0f172a;"),
        ("p", "doc-paragraph", "margin:0.75rem 0;line-height:1.7;"),
        ("p", "doc-caption", "margin:0.5rem 0;font-size:0.9rem;color:#475569;"),
        ("p", "doc-footnote", "margin:0.5rem 0;font-size:0.875rem;color:#475569;"),
        (
            "div",
            "doc-formula",
            "margin:1rem 0;padding:0.55rem 0.85rem;overflow-x:auto;background:#f8fafc;border-left:4px solid #4f46e5;border-radius:0 6px 6px 0;",
        ),
        (
            "pre",
            "doc-code",
            "margin:1rem 0;padding:0.8rem 1rem;overflow-x:auto;background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;font-size:0.9rem;",
        ),
        ("div", "doc-table-wrap", "overflow-x:auto;margin:1rem 0;"),
        (
            "figure",
            "doc-figure",
            "margin:1.35rem 0;padding:0.75rem;background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;text-align:center;",
        ),
        (
            "details",
            "doc-figure-details",
            "margin-top:0.65rem;padding-top:0.5rem;border-top:1px solid #cbd5e1;text-align:left;font-size:0.92rem;",
        ),
    ]
    for tag, cls_name, style_str in tag_class_styles:
        pattern = re.compile(rf'<{tag}\b([^>]*\bclass="[^"]*\b{re.escape(cls_name)}\b[^"]*"[^>]*)>')
        cleaned = pattern.sub(rf'<{tag}\1 style="{style_str}">', cleaned)

    plain_tag_styles = [
        ("table", "width:100%;border-collapse:collapse;margin:0.4rem 0;"),
        ("caption", "caption-side:top;text-align:left;font-weight:600;margin-bottom:0.35rem;color:#334155;"),
        ("th", "border:1px solid #cbd5e1;padding:0.45rem 0.65rem;background:#f1f5f9;text-align:left;font-weight:600;"),
        ("td", "border:1px solid #cbd5e1;padding:0.45rem 0.65rem;text-align:left;vertical-align:top;"),
        ("img", "display:block;max-width:100%;height:auto;margin:0 auto;border-radius:4px;"),
        ("figcaption", "margin-top:0.5rem;color:#334155;font-size:0.9rem;"),
        ("summary", "cursor:pointer;font-weight:600;color:#1d4ed8;"),
    ]
    for tag, style_str in plain_tag_styles:
        cleaned = re.sub(
            rf"<{tag}\b(?![^>]*\bstyle=)([^>]*)>",
            rf'<{tag}\1 style="{style_str}">',
            cleaned,
        )

    # Remove class attributes after inlining styles so LMS sanitizers keep clean HTML
    cleaned = re.sub(r'\s+class="[^"]*"', "", cleaned)

    safe_title = html.escape(title or "Lecture Notes")
    return (
        '<div style="max-width:52rem;margin:0 auto;color:#0f172a;'
        "font-family:system-ui,-apple-system,'Segoe UI',Roboto,Arial,sans-serif;line-height:1.7;\">\n"
        f'  <h2 style="margin:0 0 1rem;padding-bottom:0.6rem;border-bottom:2px solid #e2e8f0;font-size:1.5rem;line-height:1.25;">{safe_title}</h2>\n'
        f"  {cleaned}\n"
        "</div>\n"
    )
