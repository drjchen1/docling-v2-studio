"""STEM Course Study Generators & Multi-Format Accessible Publishers (HTML5, EPUB 3, Canvas LMS, Markdown, LaTeX)."""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from typing import Any, Literal

import marko

from backend.accessibility import (
    _LOCAL_OPENER,
    _resolve_ollama_base_url,
    latex_to_spoken_plain_text,
    model_supports_thinking,
)
from backend.exporters import _escape_latex, wrap_standalone_accessible_html
from backend.publishers import _BARE_XML_AMP_RE, _EPUB_CSS, latex_to_mathml
from backend.rag_store import CourseRagStore, detect_local_rag_models

StudyKind = Literal["summary_sheet", "practice_problems", "study_guide"]

STUDY_KIND_LABELS: dict[str, str] = {
    "summary_sheet": "Summary & Formula Sheet",
    "practice_problems": "Practice Problems",
    "study_guide": "Exam Review & Study Guide",
}


def normalize_solution_disclosures(md_text: str, *, force_on_problems: bool = False) -> str:
    """Normalize <details> or **Solution:** blocks into clean :::solution ... ::: markers."""
    text = md_text.strip()
    if not text:
        return ""

    # 1. Convert any raw <details><summary>...</summary>...</details> into :::solution[label] ... :::
    def _from_html_details(m: re.Match[str]) -> str:
        raw_sum = re.sub(r"<[^>]+>", "", m.group(1) or "").strip() or "Worked Solution"
        body = (m.group(2) or "").strip()
        return f"\n\n:::solution[{raw_sum}]\n{body}\n:::\n\n"

    text = re.sub(
        r"<details[^>]*>\s*<summary[^>]*>([\s\S]*?)</summary>([\s\S]*?)</details>",
        _from_html_details,
        text,
        flags=re.IGNORECASE,
    )

    # 2. Convert bare :::solution without [label] into :::solution[Worked Solution]
    text = re.sub(r"^:::solution\s*$", ":::solution[Worked Solution]", text, flags=re.MULTILINE)

    # 3. Fallback: if model wrote '**Worked Solution:**' or '#### Solution' without :::solution, wrap it
    if force_on_problems and ":::solution[" not in text:
        pattern = re.compile(
            r"(?:^|\n)(?:\*\*|#{4}\s*)(?:Worked\s+)?Solution(?:\s*\d*)?\s*:?\*\*?[ \t]*\n([\s\S]*?)(?=\n#{2,3}\s+|\Z)",
            flags=re.IGNORECASE,
        )
        text = pattern.sub(
            lambda m: f"\n\n:::solution[Worked Solution]\n{m.group(1).strip()}\n:::\n",
            text,
        )

    return text.strip()


def _normalize_math_delimiters(md_text: str) -> str:
    """Standardize $$...$$ -> \\[...\\] and $...$ -> \\(...\\) for consistent processing."""
    out = re.sub(r"\$\$([\s\S]*?)\$\$", lambda m: f"\\[{m.group(1).strip()}\\]", md_text)
    out = re.sub(r"\$([^$\n]+?)\$", lambda m: f"\\({m.group(1).strip()}\\)", out)
    return out


def _render_markdown_segment_html(
    segment_md: str,
    cite_map: dict[int, dict[str, Any]],
    *,
    interactive_citations: bool,
) -> str:
    """Render a single Markdown+LaTeX segment into clean HTML without mangling subscripts/matrices."""
    if not segment_md.strip():
        return ""

    normalized = _normalize_math_delimiters(segment_md)
    math_tokens: list[tuple[str, str]] = []

    def _stash_display(m: re.Match[str]) -> str:
        idx = len(math_tokens)
        math_tokens.append(("display", m.group(1).strip()))
        return f"\n\nSTUDYMATHTAGBLOCK{idx}ENDTAG\n\n"

    def _stash_inline(m: re.Match[str]) -> str:
        idx = len(math_tokens)
        math_tokens.append(("inline", m.group(1).strip()))
        return f"STUDYMATHTAGINLINE{idx}ENDTAG"

    protected = re.sub(r"\\\[([\s\S]*?)\\\]", _stash_display, normalized)
    protected = re.sub(r"\\\(([\s\S]*?)\\\)", _stash_inline, protected)

    if cite_map:
        def _expand_multi(m: re.Match[str]) -> str:
            nums = [n.strip() for n in m.group(1).split(",")]
            if all(n.isdigit() and int(n) in cite_map for n in nums):
                return "".join(f"STUDYCITETAG{int(n)}ENDTAG" for n in nums)
            return m.group(0)

        protected = re.sub(r"\[(\d+(?:\s*,\s*\d+)+)\]", _expand_multi, protected)
        protected = re.sub(
            r"\[(\d+)\]",
            lambda m: f"STUDYCITETAG{int(m.group(1))}ENDTAG" if int(m.group(1)) in cite_map else m.group(0),
            protected,
        )

    rendered = marko.convert(protected)

    # Ensure top-level headings inside article start at h2 (since page/card header uses h1/h3)
    rendered = re.sub(r"<h1\b([^>]*)>([\s\S]*?)</h1>", r"<h2\1>\2</h2>", rendered)

    for idx, (kind, tex) in enumerate(math_tokens):
        escaped_tex = html.escape(tex, quote=False)
        if kind == "display":
            block_html = f'<div class="doc-formula">\\[{escaped_tex}\\]</div>'
            rendered = re.sub(
                rf"<p>\s*STUDYMATHTAGBLOCK{idx}ENDTAG\s*</p>|STUDYMATHTAGBLOCK{idx}ENDTAG",
                lambda _m, bh=block_html: bh,
                rendered,
            )
        else:
            rendered = rendered.replace(f"STUDYMATHTAGINLINE{idx}ENDTAG", f"\\({escaped_tex}\\)")

    for num, c in cite_map.items():
        short_doc = str(c.get("doc_title") or "Doc")
        if len(short_doc) > 22:
            short_doc = short_doc[:20].rstrip() + "…"
        pno = int(c.get("page_no") or 1)
        if interactive_citations:
            sec = f" · {c['heading_path']}" if c.get("heading_path") else ""
            aria = html.escape(
                f"Jump to source {num}: {c.get('doc_title', 'Document')}, page {pno}{sec}",
                quote=True,
            )
            badge = (
                f'<button type="button" class="cite-pill" data-cite="{num}" aria-label="{aria}">'
                f"[{num} · {html.escape(short_doc)} p.{pno}]</button>"
            )
        else:
            badge = f'<span class="study-cite-ref">[{num} · {html.escape(short_doc)} p.{pno}]</span>'
        rendered = rendered.replace(f"STUDYCITETAG{num}ENDTAG", badge)

    return rendered


_SOLUTION_BLOCK_RE = re.compile(r":::solution\[([^\]]*)\]\s*\n([\s\S]*?)\n:::")


def render_study_html(
    md_text: str,
    citations: list[dict[str, Any]],
    *,
    interactive_citations: bool = True,
    include_sources_footer: bool = False,
) -> str:
    """Render a Study Artifact's Markdown+LaTeX+:::solution blocks into accessible HTML."""
    cite_map = {int(c["cite_index"]): c for c in citations if "cite_index" in c}
    normalized = normalize_solution_disclosures(md_text)

    parts: list[str] = []
    pos = 0
    for match in _SOLUTION_BLOCK_RE.finditer(normalized):
        before = normalized[pos : match.start()]
        if before.strip():
            parts.append(
                _render_markdown_segment_html(before, cite_map, interactive_citations=interactive_citations)
            )
        summary_label = html.escape((match.group(1) or "Worked Solution").strip())
        sol_inner_md = (match.group(2) or "").strip()
        # Demote any headings inside solution body to strong paragraphs so heading outline stays clean
        sol_inner_md = re.sub(r"^#{1,6}\s+(.+)$", r"**\1**", sol_inner_md, flags=re.MULTILINE)
        sol_html = _render_markdown_segment_html(
            sol_inner_md,
            cite_map,
            interactive_citations=interactive_citations,
        )
        parts.append(
            f'<details class="study-solution-details">'
            f"<summary>{summary_label}</summary>"
            f'<div class="study-solution-body">{sol_html}</div>'
            f"</details>"
        )
        pos = match.end()

    tail = normalized[pos:]
    if tail.strip():
        parts.append(_render_markdown_segment_html(tail, cite_map, interactive_citations=interactive_citations))

    if include_sources_footer and citations:
        src_items = []
        for c in citations:
            sec = f" ({html.escape(str(c['heading_path']))})" if c.get("heading_path") else ""
            src_items.append(
                f"<li><strong>[{int(c['cite_index'])}] {html.escape(str(c['doc_title']))}</strong>"
                f" — Page {int(c['page_no'])}{sec}</li>"
            )
        parts.append(
            '<section aria-labelledby="study-refs-heading">'
            '<h2 id="study-refs-heading">Referenced Course Notes</h2>'
            f"<ol>{''.join(src_items)}</ol>"
            "</section>"
        )

    joined = "\n".join(parts)

    # Number top-level h2/h3 headings sequentially for Table of Contents navigation
    sec_counter = 0

    def _add_sec_id(m: re.Match[str]) -> str:
        nonlocal sec_counter
        sec_counter += 1
        lvl = m.group(1)
        existing_attrs = m.group(2) or ""
        inner = m.group(3)
        if 'id="' in existing_attrs:
            return m.group(0)
        return f'<h{lvl} id="sec-{sec_counter}" class="doc-heading"{existing_attrs}>{inner}</h{lvl}>'

    joined = re.sub(r"<h([2-4])([^>]*)>([\s\S]*?)</h\1>", _add_sec_id, joined)
    return joined


def _build_offline_fallback_study_markdown(
    kind: StudyKind,
    course_name: str,
    citations: list[dict[str, Any]],
) -> str:
    """Deterministic structured study sheet when no local Ollama LLM is running."""
    lines: list[str] = [
        f"*(Generated directly from indexed Docling AST chunks — start Ollama with `qwen3.5:4b-mlx` for AI-synthesized derivations and custom practice problems.)*\n"
    ]
    if kind == "practice_problems":
        lines.append("## Self-Check Review Prompts\n")
        for idx, c in enumerate(citations[:5], start=1):
            topic = c.get("heading_path") or f"{c['doc_title']} (p.{c['page_no']})"
            lines.append(f"### Problem {idx}: {topic}\n")
            lines.append(
                f"Review and reproduce the key result or derivation from **{c['doc_title']}** (p.{c['page_no']}) [{c['cite_index']}].\n"
            )
            lines.append(f":::solution[Worked Reference Note]\n{c['content']}\n:::\n")
        return "\n".join(lines)

    lines.append(f"## Indexed Highlights — {course_name}\n")
    for c in citations:
        sec = f" — {c['heading_path']}" if c.get("heading_path") else ""
        lines.append(f"### {c['doc_title']} · p.{c['page_no']}{sec} [{c['cite_index']}]\n")
        lines.append(f"{c['content']}\n")
    return "\n".join(lines)


def generate_course_study_artifact(
    rag_store: CourseRagStore,
    *,
    course_id: str,
    kind: StudyKind,
    topic_focus: str = "",
    problem_count: int = 4,
    model: str = "auto",
    job_ids: list[str] | None = None,
    timeout: float = 150.0,
) -> dict[str, Any]:
    """Generate and persist a cited Summary Sheet, Practice Problem Set, or Exam Study Guide."""
    course = rag_store.get_course(course_id)
    if course is None:
        raise ValueError(f"Course '{course_id}' not found.")

    clean_focus = topic_focus.strip()
    if clean_focus:
        citations = rag_store.search_course(course_id, clean_focus, top_k=10, job_ids=job_ids)
    else:
        citations = rag_store.sample_course_chunks(course_id, max_chunks=12, job_ids=job_ids)

    if not citations:
        raise ValueError("This course has no indexed chunks yet. Add at least one document to the course first.")

    kind_label = STUDY_KIND_LABELS.get(kind, "Study Guide")
    title = f"{course['name']} — {kind_label}" + (f" ({clean_focus})" if clean_focus else "")

    rag_models = detect_local_rag_models(timeout=2.5)
    resolved_model: str | None = None
    if model and model != "auto":
        resolved_model = model
    elif rag_models["chat_models"]:
        resolved_model = rag_models["chat_models"][0]["id"]

    if not resolved_model:
        md_out = _build_offline_fallback_study_markdown(kind, course["name"], citations)
        saved = rag_store.save_study_artifact(
            course_id=course_id,
            kind=kind,
            title=title,
            topic_focus=clean_focus,
            model_used=None,
            markdown_content=md_out,
            citations=citations,
        )
        saved["rendered_html"] = render_study_html(md_out, citations, interactive_citations=True)
        return saved

    context_blocks = []
    for c in citations:
        sec = f" | Section: {c['heading_path']}" if c.get("heading_path") else ""
        context_blocks.append(
            f"[{c['cite_index']}] Document: {c['doc_title']} | Page: {c['page_no']} | Type: {c['kind']}{sec}\n"
            f"{c['content']}"
        )
    joined_context = "\n\n---\n\n".join(context_blocks)
    n_probs = max(2, min(8, int(problem_count or 4)))
    focus_instruction = f"\nFocus specifically on: {clean_focus}\n" if clean_focus else ""

    if kind == "summary_sheet":
        task_prompt = (
            "Create a rigorous, student-friendly STEM Summary & Formula Sheet strictly from the numbered course notes.\n"
            "Structure with `##` and `###` Markdown headings:\n"
            "1. `## Core Concepts & Intuition` — concise synthesis with inline `[N]` citations.\n"
            "2. `## Key Theorems, Conditions & Properties` — state hypotheses carefully with `[N]` citations.\n"
            "3. `## Master Formula & Notation Reference` — display equations `\\[ ... \\]` plus clear symbol definitions."
        )
    elif kind == "practice_problems":
        task_prompt = (
            f"Create {n_probs} graded STEM practice problems (from warm-up calculation to exam-level application) "
            "grounded strictly in the methods, theorems, and notation of the numbered course notes.\n"
            "CRITICAL FORMATTING RULES:\n"
            "1. Give each problem its own heading: `### Problem 1 (Warm-Up)` ... `### Problem N (...)`.\n"
            "2. Cite the relevant lecture note concept inline like `[1]`.\n"
            "3. Immediately after each problem statement, wrap the complete step-by-step derivation inside:\n"
            ":::solution[Worked Solution]\n"
            "Step-by-step solution using \\( ... \\) and \\[ ... \\] ...\n"
            ":::\n"
            "Never place `#` headings inside `:::solution`."
        )
    else:
        task_prompt = (
            "Create a comprehensive Exam Review & Study Guide strictly grounded in the numbered course notes.\n"
            "Structure with `##` and `###` Markdown headings:\n"
            "1. `## Learning Objectives Checklist` — concrete skills to master (`[N]` citations).\n"
            "2. `## Problem-Solving Playbook` — step-by-step recipes for when & how to apply each method (`[N]`).\n"
            "3. `## Common Exam Pitfalls & Sign/Domain Checks` — subtle mistakes to watch out for.\n"
            "4. `## Quick Self-Test (2 Questions)` — write `### Self-Test 1` and `### Self-Test 2`, each followed by a "
            "`:::solution[Worked Answer]\\n...\\n:::` collapsible answer block."
        )

    system_prompt = (
        "You are an expert STEM professor creating accessible course study materials from indexed lecture notes.\n"
        "Rules:\n"
        "- Use ONLY concepts, notation, and theorems supported by the provided sources, citing them as [1], [2], etc.\n"
        "- Write all inline math with \\( ... \\) and all display equations with \\[ ... \\].\n"
        "- Do not include a top-level `#` document title (start sections at `##`)."
    )
    user_prompt = (
        f"Course: {course['name']}\n{focus_instruction}\n"
        f"Task:\n{task_prompt}\n\n"
        f"Indexed Course Notes:\n{joined_context}"
    )

    body: dict[str, Any] = {
        "model": resolved_model,
        "stream": False,
        "keep_alive": 0,
        "options": {
            "temperature": 0.25 if kind == "practice_problems" else 0.15,
            "num_predict": 1800,
        },
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if model_supports_thinking(resolved_model):
        body["think"] = False

    req = urllib.request.Request(
        f"{_resolve_ollama_base_url()}/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with _LOCAL_OPENER.open(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        md_out = str((raw.get("message") or {}).get("content") or "").strip()
        md_out = re.sub(r"<think>[\s\S]*?</think>", "", md_out).strip()
        # Strip accidental top H1 if model emitted one
        md_out = re.sub(r"^#\s+[^\n]+\n+", "", md_out, count=1).strip()
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        md_out = _build_offline_fallback_study_markdown(kind, course["name"], citations)
        resolved_model = None

    md_out = normalize_solution_disclosures(
        md_out,
        force_on_problems=(kind in {"practice_problems", "study_guide"}),
    )

    saved = rag_store.save_study_artifact(
        course_id=course_id,
        kind=kind,
        title=title,
        topic_focus=clean_focus,
        model_used=resolved_model,
        markdown_content=md_out,
        citations=citations,
    )
    saved["rendered_html"] = render_study_html(md_out, citations, interactive_citations=True)
    return saved


# ---------------- Multi-Format Study Artifact Publishers ----------------

def _export_study_markdown(artifact: dict[str, Any]) -> str:
    """Portable Markdown with $...$ / $$...$$ math and <details><summary> worked solutions."""
    title = artifact["title"]
    md = normalize_solution_disclosures(artifact["markdown_content"])
    # Convert \(...\) -> $...$ and \[...\] -> $$...$$ for GitHub/Obsidian/Quarto portability
    md = re.sub(r"\\\[([\s\S]*?)\\\]", lambda m: f"$$\n{m.group(1).strip()}\n$$", md)
    md = re.sub(r"\\\(([\s\S]*?)\\\)", lambda m: f"${m.group(1).strip()}$", md)

    def _to_details(m: re.Match[str]) -> str:
        lbl = (m.group(1) or "Worked Solution").strip()
        inner = (m.group(2) or "").strip()
        return f"<details>\n<summary>{lbl}</summary>\n\n{inner}\n\n</details>"

    md = _SOLUTION_BLOCK_RE.sub(_to_details, md)

    lines = [f"# {title}", ""]
    if artifact.get("topic_focus"):
        lines.append(f"*Topic focus: {artifact['topic_focus']}*\n")
    lines.append(md)

    citations = artifact.get("citations") or []
    if citations:
        lines.extend(["", "---", "", "## Referenced Course Notes", ""])
        for c in citations:
            sec = f" ({c['heading_path']})" if c.get("heading_path") else ""
            lines.append(f"{c['cite_index']}. **{c['doc_title']}** — p.{c['page_no']}{sec}")
    lines.append("")
    return "\n".join(lines)


def _export_study_lms_html(artifact: dict[str, Any]) -> str:
    """Inline-styled, sanitizer-safe HTML snippet for Canvas, Brightspace, and Moodle."""
    body = render_study_html(
        artifact["markdown_content"],
        artifact.get("citations") or [],
        interactive_citations=False,
        include_sources_footer=True,
    )
    replacements = [
        ("h2", "doc-heading", "margin:1.35rem 0 0.5rem;font-size:1.3rem;line-height:1.3;color:#0f172a;"),
        ("h3", "doc-heading", "margin:1.15rem 0 0.45rem;font-size:1.12rem;line-height:1.3;color:#0f172a;"),
        ("h4", "doc-heading", "margin:1.05rem 0 0.4rem;font-size:1.02rem;line-height:1.3;color:#0f172a;"),
        (
            "div",
            "doc-formula",
            "margin:0.95rem 0;padding:0.55rem 0.85rem;overflow-x:auto;background:#f8fafc;border-left:4px solid #4f46e5;border-radius:0 6px 6px 0;",
        ),
        (
            "details",
            "study-solution-details",
            "margin:0.85rem 0 1.25rem;padding:0.65rem 0.9rem;background:#f8fafc;border:1px solid #cbd5e1;border-left:4px solid #1d4ed8;border-radius:6px;",
        ),
        (
            "div",
            "study-solution-body",
            "margin-top:0.55rem;padding-top:0.5rem;border-top:1px solid #e2e8f0;",
        ),
        (
            "span",
            "study-cite-ref",
            "font-size:0.85em;color:#475569;font-weight:600;",
        ),
    ]
    cleaned = body
    for tag, cls_name, style_str in replacements:
        pat = re.compile(rf'<{tag}\b([^>]*\bclass="[^"]*\b{re.escape(cls_name)}\b[^"]*"[^>]*)>')
        cleaned = pat.sub(rf'<{tag}\1 style="{style_str}">', cleaned)

    for tag, style_str in [
        ("p", "margin:0.7rem 0;line-height:1.7;"),
        ("summary", "cursor:pointer;font-weight:700;color:#1d4ed8;"),
        ("table", "width:100%;border-collapse:collapse;margin:0.75rem 0;"),
        ("th", "border:1px solid #cbd5e1;padding:0.45rem 0.65rem;background:#f1f5f9;text-align:left;font-weight:600;"),
        ("td", "border:1px solid #cbd5e1;padding:0.45rem 0.65rem;text-align:left;vertical-align:top;"),
    ]:
        cleaned = re.sub(rf"<{tag}\b(?![^>]*\bstyle=)([^>]*)>", rf'<{tag}\1 style="{style_str}">', cleaned)

    cleaned = re.sub(r'\s+class="[^"]*"', "", cleaned)
    safe_title = html.escape(artifact["title"])
    return (
        '<div style="max-width:52rem;margin:0 auto;color:#0f172a;'
        "font-family:system-ui,-apple-system,'Segoe UI',Roboto,Arial,sans-serif;line-height:1.7;\">\n"
        f'  <h2 style="margin:0 0 1rem;padding-bottom:0.6rem;border-bottom:2px solid #e2e8f0;font-size:1.5rem;line-height:1.25;">{safe_title}</h2>\n'
        f"  {cleaned}\n"
        "</div>\n"
    )


def _export_study_epub3(artifact: dict[str, Any]) -> bytes:
    """Build a valid OCF 3.3 EPUB 3 eBook with native W3C MathML and collapsible <details> solutions."""
    title = artifact["title"]
    safe_title = html.escape(title)
    book_uuid = f"urn:uuid:{uuid.uuid4()}"
    modified_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    citations = artifact.get("citations") or []
    cite_map = {int(c["cite_index"]): c for c in citations if "cite_index" in c}
    normalized = normalize_solution_disclosures(artifact["markdown_content"])

    has_mathml = False

    def _segment_to_xhtml(seg_md: str) -> str:
        nonlocal has_mathml
        if not seg_md.strip():
            return ""
        norm = _normalize_math_delimiters(seg_md)
        math_slots: list[tuple[Literal["inline", "block"], str]] = []

        def _s_disp(m: re.Match[str]) -> str:
            idx = len(math_slots)
            math_slots.append(("block", m.group(1).strip()))
            return f"\n\nEPUBMATHBLOCK{idx}END\n\n"

        def _s_inl(m: re.Match[str]) -> str:
            idx = len(math_slots)
            math_slots.append(("inline", m.group(1).strip()))
            return f"EPUBMATHINLINE{idx}END"

        prot = re.sub(r"\\\[([\s\S]*?)\\\]", _s_disp, norm)
        prot = re.sub(r"\\\(([\s\S]*?)\\\)", _s_inl, prot)
        if cite_map:
            prot = re.sub(
                r"\[(\d+)\]",
                lambda m: (
                    f"[{int(m.group(1))} · {cite_map[int(m.group(1))].get('doc_title', 'Doc')} p.{cite_map[int(m.group(1))].get('page_no', 1)}]"
                    if int(m.group(1)) in cite_map
                    else m.group(0)
                ),
                prot,
            )
        raw_html = marko.convert(prot)
        raw_html = re.sub(r"<h1\b([^>]*)>([\s\S]*?)</h1>", r"<h2\1>\2</h2>", raw_html)
        # Self-close void HTML tags for strict XHTML compliance
        raw_html = re.sub(r"<br\s*>", "<br />", raw_html)
        raw_html = re.sub(r"<hr\s*>", "<hr />", raw_html)
        raw_html = _BARE_XML_AMP_RE.sub("&amp;", raw_html)

        for idx, (mode, tex) in enumerate(math_slots):
            has_mathml = True
            mml = latex_to_mathml(tex, display=mode)
            if mode == "block":
                blk = f'<div class="math-block">{mml}</div>'
                raw_html = re.sub(
                    rf"<p>\s*EPUBMATHBLOCK{idx}END\s*</p>|EPUBMATHBLOCK{idx}END",
                    lambda _m, b=blk: b,
                    raw_html,
                )
            else:
                raw_html = raw_html.replace(f"EPUBMATHINLINE{idx}END", mml)
        return raw_html

    xhtml_parts: list[str] = []
    pos = 0
    for match in _SOLUTION_BLOCK_RE.finditer(normalized):
        before = normalized[pos : match.start()]
        if before.strip():
            xhtml_parts.append(_segment_to_xhtml(before))
        sum_lbl = html.escape((match.group(1) or "Worked Solution").strip())
        sol_md = re.sub(r"^#{1,6}\s+(.+)$", r"**\1**", (match.group(2) or "").strip(), flags=re.MULTILINE)
        sol_xhtml = _segment_to_xhtml(sol_md)
        xhtml_parts.append(
            f'<details class="fig-details"><summary>{sum_lbl}</summary><div>{sol_xhtml}</div></details>'
        )
        pos = match.end()

    tail = normalized[pos:]
    if tail.strip():
        xhtml_parts.append(_segment_to_xhtml(tail))

    if citations:
        ref_lis = "".join(
            f"<li><strong>[{int(c['cite_index'])}] {html.escape(str(c['doc_title']))}</strong> — Page {int(c['page_no'])}</li>"
            for c in citations
        )
        xhtml_parts.append(f"<h2>Referenced Course Notes</h2><ol>{ref_lis}</ol>")

    body_xhtml = "\n".join(xhtml_parts) or "<p>(Empty study guide)</p>"

    toc_entries: list[tuple[str, str]] = []
    sec_counter = 0

    def _id_headings(m: re.Match[str]) -> str:
        nonlocal sec_counter
        sec_counter += 1
        lvl = m.group(1)
        inner = m.group(2)
        sec_id = f"sec-{sec_counter}"
        plain = re.sub(r"<[^>]+>", "", inner).strip() or f"Section {sec_counter}"
        if int(lvl) <= 3:
            toc_entries.append((sec_id, html.unescape(plain)))
        return f'<h{lvl} id="{sec_id}">{inner}</h{lvl}>'

    body_xhtml = re.sub(r"<h([2-4])>([\s\S]*?)</h\1>", _id_headings, body_xhtml)
    if not toc_entries:
        toc_entries.append(("doc-top", title))

    content_xhtml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="en" lang="en">
<head>
  <meta charset="utf-8" />
  <title>{safe_title}</title>
  <link rel="stylesheet" type="text/css" href="styles/ebook.css" />
</head>
<body>
  <main epub:type="bodymatter">
    <header class="doc-header">
      <h1 id="doc-top">{safe_title}</h1>
      <p class="doc-meta-line">Accessible EPUB 3 · Docling v2 Studio Course Hub</p>
    </header>
    <article>
      {body_xhtml}
    </article>
  </main>
</body>
</html>
"""
    # Validate strict XML well-formedness; fall back to escaped paragraphs if needed
    try:
        ET.fromstring(content_xhtml.encode("utf-8"))
    except ET.ParseError:
        safe_fallback = "<p>" + html.escape(artifact["markdown_content"]).replace("\n\n", "</p><p>") + "</p>"
        content_xhtml = content_xhtml.replace(body_xhtml, safe_fallback)
        toc_entries = [("doc-top", title)]

    toc_items_xhtml = "\n        ".join(
        f'<li><a href="content.xhtml#{html.escape(sid, quote=True)}">{html.escape(slbl)}</a></li>'
        for sid, slbl in toc_entries
    )
    nav_xhtml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="en" lang="en">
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
</body>
</html>
"""
    content_props = ' properties="mathml"' if has_mathml else ""
    math_feat = "\n    <meta property=\"schema:accessibilityFeature\">MathML</meta>" if has_mathml else ""
    package_opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id" xml:lang="en">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="book-id">{book_uuid}</dc:identifier>
    <dc:title>{safe_title}</dc:title>
    <dc:language>en</dc:language>
    <dc:creator>Docling v2 Studio</dc:creator>
    <meta property="dcterms:modified">{modified_iso}</meta>
    <meta property="schema:accessMode">textual</meta>
    <meta property="schema:accessModeSufficient">textual</meta>
    <meta property="schema:accessibilityFeature">structuralNavigation</meta>
    <meta property="schema:accessibilityFeature">tableOfContents</meta>{math_feat}
    <meta property="schema:accessibilityHazard">none</meta>
    <meta property="schema:accessibilitySummary">WCAG 2.2 AA STEM study guide with native W3C MathML equations and expandable worked solutions.</meta>
  </metadata>
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav" />
    <item id="css" href="styles/ebook.css" media-type="text/css" />
    <item id="content" href="content.xhtml" media-type="application/xhtml+xml"{content_props} />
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
    buf = BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        mime_info = zipfile.ZipInfo("mimetype")
        mime_info.compress_type = zipfile.ZIP_STORED
        zf.writestr(mime_info, b"application/epub+zip")
        zf.writestr("META-INF/container.xml", container_xml.encode("utf-8"))
        zf.writestr("EPUB/package.opf", package_opf.encode("utf-8"))
        zf.writestr("EPUB/nav.xhtml", nav_xhtml.encode("utf-8"))
        zf.writestr("EPUB/styles/ebook.css", _EPUB_CSS.encode("utf-8"))
        zf.writestr("EPUB/content.xhtml", content_xhtml.encode("utf-8"))
    return buf.getvalue()


def _inline_md_to_latex(line: str) -> str:
    """Convert inline Markdown bold/italic + math into clean LaTeX without touching math *."""
    s = re.sub(r"\\\(([\s\S]*?)\\\)", lambda m: f"${m.group(1).strip()}$", line)
    parts = re.split(r"(\$[^$\n]+?\$)", s)
    out: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            out.append(part)
        else:
            esc = _escape_latex(part)
            esc = re.sub(r"\*\*([^*]+)\*\*", r"\\textbf{\1}", esc)
            esc = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\\textit{\1}", esc)
            out.append(esc)
    return "".join(out)


def _export_study_latex(artifact: dict[str, Any]) -> str:
    """Convert a Study Artifact into a compilable Overleaf-ready .tex document."""
    title = artifact["title"]
    md = normalize_solution_disclosures(artifact["markdown_content"])
    md = _SOLUTION_BLOCK_RE.sub(
        lambda m: f"\n\n### {(m.group(1) or 'Worked Solution').strip()}\n{(m.group(2) or '').strip()}\n",
        md,
    )
    md = _normalize_math_delimiters(md)

    # Stash display \[ ... \] blocks so line-by-line conversion never escapes equations
    disp_blocks: list[str] = []

    def _stash_disp(m: re.Match[str]) -> str:
        idx = len(disp_blocks)
        disp_blocks.append(m.group(1).strip())
        return f"\nLATEXDISPLAYSLOT{idx}END\n"

    staged = re.sub(r"\\\[([\s\S]*?)\\\]", _stash_disp, md)

    lines: list[str] = [
        r"\documentclass[11pt]{article}",
        r"\usepackage[utf8]{inputenc}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage[margin=1in]{geometry}",
        r"\usepackage{amsmath,amssymb,amsthm}",
        r"\usepackage{booktabs}",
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

    for raw_line in staged.splitlines():
        s = raw_line.strip()
        if not s:
            _close_list()
            lines.append("")
            continue

        m_disp = re.fullmatch(r"LATEXDISPLAYSLOT(\d+)END", s)
        if m_disp:
            _close_list()
            tex_eq = disp_blocks[int(m_disp.group(1))]
            lines.extend([r"\[", tex_eq, r"\]", ""])
            continue

        if s.startswith("### "):
            _close_list()
            lines.extend([rf"\subsection*{{{_inline_md_to_latex(s[4:].strip())}}}", ""])
            continue
        if s.startswith("## "):
            _close_list()
            lines.extend([rf"\section{{{_inline_md_to_latex(s[3:].strip())}}}", ""])
            continue
        if s.startswith("# "):
            _close_list()
            lines.extend([rf"\section{{{_inline_md_to_latex(s[2:].strip())}}}", ""])
            continue

        m_ul = re.match(r"^[-*]\s+(.+)$", s)
        if m_ul:
            if in_list != "itemize":
                _close_list()
                lines.append(r"\begin{itemize}")
                in_list = "itemize"
            lines.append(rf"  \item {_inline_md_to_latex(m_ul.group(1))}")
            continue

        m_ol = re.match(r"^\d+\.\s+(.+)$", s)
        if m_ol:
            if in_list != "enumerate":
                _close_list()
                lines.append(r"\begin{enumerate}")
                in_list = "enumerate"
            lines.append(rf"  \item {_inline_md_to_latex(m_ol.group(1))}")
            continue

        _close_list()
        lines.append(_inline_md_to_latex(s))

    _close_list()

    citations = artifact.get("citations") or []
    if citations:
        lines.extend(["", r"\section*{Referenced Course Notes}", r"\begin{enumerate}"])
        for c in citations:
            sec = f" ({c['heading_path']})" if c.get("heading_path") else ""
            lines.append(
                rf"  \item \textbf{{{_escape_latex(str(c['doc_title']))}}} --- Page {int(c['page_no'])}{_escape_latex(sec)}"
            )
        lines.extend([r"\end{enumerate}", ""])

    lines.extend([r"\end{document}", ""])
    return "\n".join(lines)


def export_study_artifact(
    artifact: dict[str, Any],
    fmt: str,
) -> tuple[bytes, str, str] | None:
    """Export a saved Study Artifact into ('html', 'epub', 'lms_html', 'md', 'tex').

    Returns (content_bytes, media_type, download_filename) or None if format unknown.
    """
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", artifact["title"]).strip("_")[:60] or artifact["artifact_id"]

    if fmt == "html":
        body = render_study_html(
            artifact["markdown_content"],
            artifact.get("citations") or [],
            interactive_citations=False,
            include_sources_footer=True,
        )
        pipe_lbl = f"Course Hub · {artifact.get('model_used') or 'Docling AST'}"
        full_html = wrap_standalone_accessible_html(artifact["title"], body, pipeline_label=pipe_lbl)
        return full_html.encode("utf-8"), "text/html; charset=utf-8", f"{slug}.html"

    if fmt == "epub":
        epub_bytes = _export_study_epub3(artifact)
        return epub_bytes, "application/epub+zip", f"{slug}.epub"

    if fmt == "lms_html":
        lms = _export_study_lms_html(artifact)
        return lms.encode("utf-8"), "text/html; charset=utf-8", f"{slug}.lms.html"

    if fmt == "md":
        md = _export_study_markdown(artifact)
        return md.encode("utf-8"), "text/markdown; charset=utf-8", f"{slug}.md"

    if fmt == "tex":
        tex = _export_study_latex(artifact)
        return tex.encode("utf-8"), "application/x-tex; charset=utf-8", f"{slug}.tex"

    return None
