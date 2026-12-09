"""Phase 3 Two-Speed Hybrid OCR: suspicious block flagging and high-res crop VLM re-reading."""

from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from io import BytesIO
from pathlib import Path
from typing import Any

from docling_core.types.doc import DoclingDocument
from docling_core.types.doc.common.reference import ProvenanceItem
from docling_core.types.doc.document import (
    FormulaItem,
    ListItem,
    PictureItem,
    SectionHeaderItem,
    TableItem,
    TextItem,
    TitleItem,
)
from PIL import Image, ImageOps

from backend.accessibility import (
    _check_latex_balance,
    _iter_semantic_stream,
    _LOCAL_OPENER,
    _resolve_ollama_base_url,
    detect_local_vision_models,
    format_ollama_http_error,
    model_supports_thinking,
)
from backend.dataset import _union_prov
from backend.exporters import (
    _clean_latex_formula,
    _normalize_bbox,
    _page_dimensions,
    _safe_text,
)

_MATRIX_OR_ALIGNED_RE = re.compile(
    r"\\begin\{(?:b?matrix|pmatrix|vmatrix|Vmatrix|cases|aligned|align\*?|array)\}"
)
_NESTED_INT_GLITCH_RE = re.compile(r"\\int(?:_\{?[^{}\s]*\}?)?(?:\^\{?[^{}\s]*\}?)?[^=;,]*\\int")
_REPEATED_EQ_GLITCH_RE = re.compile(r"([A-Za-z\\][A-Za-z0-9_{}()\\]{2,18}=)[^\n]{0,25}\[\s*\1")
_AMP_XI_PROSE_RE = re.compile(r"(?<=[A-Za-z0-9)])\s*(?:ζ|\\xi|\$\\xi\$|\\\(\\xi\\\))\s*(?=[A-Z0-9(])")
_KNOWN_OCR_TYPOS_RE = re.compile(
    r"\b(?:ergensectors?|e-isenvectors?|constable\s+manifold|wr[öo]nskian)\b|\\vec\{\\delta\}|\[illegible\]|f\(so[A-Z]",
    re.IGNORECASE,
)


def pick_best_crop_vlm(requested: str = "auto") -> str | None:
    """Select the strongest 8 GB-safe local Ollama VLM for tight handwritten math crops."""
    available = detect_local_vision_models()
    if requested and requested != "auto":
        return requested
    if not available:
        return None

    # Benchmark on 8 GB Apple Silicon showed qwen3.5:0.8b-mlx runs ~8x faster (~3s/crop, 1.16 GB)
    # while outperforming 3B GGUF builds on handwritten radicals, exponents, and boxed fractions.
    ids = [m["id"] for m in available]
    for preferred_sub in (
        "qwen3.5:0.8b",
        "glm-ocr",
        "glmocr",
        "lightonocr",
        "lighton-ocr",
        "moon-ocr",
        "qwen3.5:4b",
        "gemma4",
        "qwen3-vl:4b",
        "granite-vision",
        "qwen2.5vl:3b",
    ):
        for mid in ids:
            if preferred_sub in mid.lower():
                return mid
    return ids[0]


def is_glm_ocr_model(model_name: str) -> bool:
    """Return True if the chosen model is a GLM-OCR variant expecting strict task prefixes."""
    return bool(re.search(r"glm-?ocr", (model_name or "").lower()))


def is_lighton_ocr_model(model_name: str) -> bool:
    """Return True if the chosen model is a LightOnOCR / Moon-OCR variant expecting an empty prompt."""
    return bool(re.search(r"lighton-?ocr|moon-?ocr", (model_name or "").lower()))


def detect_suspicious_blocks(doc: DoclingDocument) -> list[dict[str, Any]]:
    """Identify blocks in a fast 500M DoclingDocument that warrant high-res crop refinement."""
    stream = _iter_semantic_stream(doc)
    dims = _page_dimensions(doc)
    flagged: list[dict[str, Any]] = []

    for entry in stream:
        item = entry["item"]
        label = entry["label"]
        if isinstance(item, (PictureItem, TableItem)) or label in ("picture", "table"):
            continue

        provs = getattr(item, "prov", None) or []
        if not provs:
            continue

        pno = entry["page_no"]
        norm_bbox = None
        if pno in dims:
            pw, ph = dims[pno]
            norm_bbox = _normalize_bbox(provs[0].bbox, pw, ph)

        text = (entry["text"] or "").strip()
        if not text:
            continue

        reasons: list[str] = []
        priority = 0

        if isinstance(item, FormulaItem) or label == "formula":
            cleaned = _clean_latex_formula(text)
            latex_err = _check_latex_balance(cleaned)
            if latex_err:
                reasons.append(f"LaTeX syntax issue ({latex_err})")
                priority = max(priority, 100)
            if _REPEATED_EQ_GLITCH_RE.search(cleaned) or _NESTED_INT_GLITCH_RE.search(cleaned):
                reasons.append("Suspected garbled or repeated equation tokens")
                priority = max(priority, 95)
            if _MATRIX_OR_ALIGNED_RE.search(cleaned):
                reasons.append("Matrix or multi-line derivation")
                priority = max(priority, 85)
            if _KNOWN_OCR_TYPOS_RE.search(cleaned):
                reasons.append("Known handwriting symbol confusion")
                priority = max(priority, 82)
        else:
            for expr in entry.get("inline_math") or []:
                if _check_latex_balance(expr):
                    reasons.append("Unbalanced inline math expression")
                    priority = max(priority, 92)
                    break
                if _NESTED_INT_GLITCH_RE.search(expr):
                    reasons.append("Suspected misread radical/integral in inline math")
                    priority = max(priority, 88)
                    break

            if _AMP_XI_PROSE_RE.search(text):
                reasons.append("Probable '&' misread as ζ or \\xi")
                priority = max(priority, 80)
            if _KNOWN_OCR_TYPOS_RE.search(text):
                reasons.append("Known handwriting word/symbol confusion")
                priority = max(priority, 84)

        if reasons:
            flagged.append(
                {
                    "self_ref": entry["self_ref"],
                    "page_no": pno,
                    "label": label,
                    "current_text": text,
                    "reasons": reasons,
                    "priority": priority,
                    "bbox": norm_bbox,
                }
            )

    return flagged


def _build_ref_lookup(doc: DoclingDocument) -> dict[str, Any]:
    lookup: dict[str, Any] = {}
    for item, _ in doc.iterate_items():
        ref = getattr(item, "self_ref", None)
        if ref:
            lookup[ref] = item
    for grp in getattr(doc, "groups", None) or []:
        ref = getattr(grp, "self_ref", None)
        if ref:
            lookup[ref] = grp
    return lookup


def crop_refs_from_page(
    doc: DoclingDocument,
    refs: list[str],
    pages_dir: Path,
    *,
    pad_x: int = 20,
    pad_y: int = 14,
) -> tuple[Image.Image, int, dict[str, float]] | None:
    """Crop the union bounding box of one or more Docling refs from the rendered page PNG."""
    ref_map = _build_ref_lookup(doc)
    dims = _page_dimensions(doc)
    provs: list[ProvenanceItem] = []

    for r in refs:
        node = ref_map.get(r)
        if node is None:
            continue
        node_provs = getattr(node, "prov", None) or []
        if node_provs:
            provs.extend(node_provs)
        else:
            # Walk up to parent container if child fragment had no prov
            parent_ref = getattr(node, "parent", None)
            while parent_ref is not None:
                try:
                    parent = parent_ref.resolve(doc)
                except Exception:
                    break
                p_provs = getattr(parent, "prov", None) or []
                if p_provs:
                    provs.extend(p_provs)
                    break
                parent_ref = getattr(parent, "parent", None)

    merged = _union_prov(provs)
    if merged is None:
        return None

    page_no = int(merged.page_no)
    page_png = pages_dir / f"page_{page_no:03d}.png"
    if not page_png.is_file():
        return None

    with Image.open(page_png) as page_im:
        rgb = page_im.convert("RGB")

    iw, ih = rgb.size
    pw, ph = dims.get(page_no, (float(iw), float(ih)))
    norm = _normalize_bbox(merged.bbox, pw, ph)
    if norm is None:
        return None

    left = max(0, int(round(norm["x0"] * iw)) - pad_x)
    top = max(0, int(round(norm["y0"] * ih)) - pad_y)
    right = min(iw, int(round(norm["x1"] * iw)) + pad_x)
    bottom = min(ih, int(round(norm["y1"] * ih)) + pad_y)
    if right - left < 8 or bottom - top < 8:
        return None

    crop = rgb.crop((left, top, right, bottom))
    # Upscale very short single-line crops so subscripts and primes are sharp
    cw, ch = crop.size
    if ch < 72:
        scale = min(2.2, 80.0 / float(max(1, ch)))
        crop = crop.resize((max(1, int(cw * scale)), max(1, int(ch * scale))), Image.Resampling.LANCZOS)
    elif max(cw, ch) > 1280:
        scale = 1280.0 / float(max(cw, ch))
        crop = crop.resize((max(1, int(cw * scale)), max(1, int(ch * scale))), Image.Resampling.LANCZOS)

    return crop, page_no, norm


def _clean_crop_transcription(raw: str, label: str) -> str:
    """Clean raw VLM output into pure LaTeX (for formula) or prose with $...$ inline math."""
    text = re.sub(r"<think>[\s\S]*?</think>", "", raw or "").strip()
    # Unwrap fenced code blocks if emitted
    fence_m = re.match(r"^```(?:latex|tex|markdown|md|text)?\s*([\s\S]*?)\s*```$", text, flags=re.IGNORECASE)
    if fence_m:
        text = fence_m.group(1).strip()

    # Strip echoed task prefixes (e.g. GLM-OCR prefixes) and runaway repetition tails
    text = re.sub(r"^(?:formula|text|table)\s+recognition\s*:\s*", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"(.{4,40}?)\1{6,}[\s\S]*$", r"\1", text).strip()

    if label == "formula":
        text = _clean_latex_formula(text)
        # Strip accidental leading "LaTeX:" prefix
        text = re.sub(r"^(?:latex|equation|formula)\s*:\s*", "", text, flags=re.IGNORECASE).strip()
        return text

    # Normalize \(...\) -> $...$ and \[...\] -> $...$ inside single-block prose/headings/list items
    text = re.sub(r"\\\(([\s\S]*?)\\\)", lambda m: f"${m.group(1).strip()}$", text)
    text = re.sub(r"\\\[([\s\S]*?)\\\]", lambda m: f"${m.group(1).strip()}$", text)
    text = re.sub(r"\$\$([\s\S]*?)\$\$", lambda m: f"${m.group(1).strip()}$", text)

    if label in ("title", "section_header"):
        text = re.sub(r"^#+\s*", "", text).strip()
    elif label == "list_item":
        text = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", text).strip()

    # Collapse multi-line soft wraps in prose blocks into one clean line
    text = re.sub(r"\s*\n+\s*", " ", text)
    return re.sub(r" {2,}", " ", text).strip()


_CROP_OCR_SYSTEM_PROMPT = (
    "You are a strict verbatim optical character and handwriting recognizer (OCR), NOT a math solver or tutor.\n"
    "Hard rules:\n"
    "1. Read ONLY the exact characters, words, and mathematical symbols physically written in the image.\n"
    "2. Do NOT reason, explain, solve, evaluate, simplify, or complete unfinished expressions (if a line ends at '=', stop at '=').\n"
    "3. Preserve any mathematical or algebraic mistakes made by the writer exactly as written."
)


def transcribe_crop_with_ollama(
    crop_img: Image.Image,
    *,
    label: str,
    model: str = "auto",
    unload_after: bool = True,
    timeout: float = 90.0,
    raise_on_error: bool = False,
) -> tuple[str | None, str | None]:
    """Run a local Ollama vision model on a tight cropped block image. Returns (cleaned_text, model_used)."""
    resolved_model = pick_best_crop_vlm(model)
    if not resolved_model:
        if raise_on_error:
            raise RuntimeError(
                "No healthy local Ollama vision model is available. Ensure Ollama is running with a working vision model."
            )
        return None, None

    lighton_mode = is_lighton_ocr_model(resolved_model)
    send_img = ImageOps.expand(crop_img, border=18, fill="white") if lighton_mode else crop_img

    buf = BytesIO()
    send_img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    if is_glm_ocr_model(resolved_model):
        # GLM-OCR is trained strictly on conditional task prefixes without a conversational system prompt
        if label == "formula":
            glm_prefix = "Formula Recognition:"
        elif label == "table":
            glm_prefix = "Table Recognition:"
        else:
            glm_prefix = "Text Recognition:"
        messages: list[dict[str, Any]] = [
            {
                "role": "user",
                "content": glm_prefix,
                "images": [b64],
            }
        ]
        options: dict[str, Any] = {
            "temperature": 0.0,
            "num_predict": 380,
            "repeat_penalty": 1.12,
        }
    elif lighton_mode:
        # LightOnOCR-3 is trained strictly on an empty user prompt ("") for pure Markdown + LaTeX transcription
        messages = [
            {
                "role": "user",
                "content": "",
                "images": [b64],
            }
        ]
        options = {
            "temperature": 0.0,
            "num_predict": 420,
            "repeat_penalty": 1.1,
        }
    else:
        if label == "formula":
            prompt = (
                "Transcribe verbatim ONLY the handwritten mathematical expression visible in this cropped image into LaTeX.\n"
                "Rules:\n"
                "- Output ONLY the raw LaTeX expression (no $$ delimiters, no markdown fences, no commentary).\n"
                "- Do NOT solve, simplify, evaluate integrals/derivatives, or fill in missing steps—copy the exact notation as written.\n"
                "- Preserve every column and row of matrices (\\begin{bmatrix}...\\end{bmatrix}), integral/sum limits, "
                "primes ('), square roots (\\sqrt{...}), and vector arrows (\\vec{x}, \\vec{0}).\n"
                "- Use \\begin{aligned} ... \\end{aligned} only if multiple lines are visibly written in the image."
            )
        elif label in ("title", "section_header"):
            prompt = (
                "Transcribe verbatim ONLY the handwritten heading visible in this cropped image as a single plain line.\n"
                "Rules:\n"
                "- Output ONLY the heading text as written (no '#' markdown prefix, no commentary, no rewriting).\n"
                "- Transcribe handwritten ampersands as '&' (never as ζ or \\xi).\n"
                "- Wrap any inline mathematical symbols in $...$."
            )
        else:
            prompt = (
                "Transcribe verbatim ONLY the handwritten note text visible in this cropped image.\n"
                "Rules:\n"
                "- Output ONLY the transcribed text (no markdown fences, no explanations, no problem solving).\n"
                "- Do NOT answer questions, simplify expressions, or complete unfinished equations—transcribe strictly what is on the page.\n"
                "- Keep English words as plain text and wrap inline math expressions in $...$.\n"
                "- Pay close attention to mathematical terms (e.g. Eigenvectors, Wronskian, Unstable manifold), "
                "square roots (\\sqrt{...}), integrals (\\int), and parentheses '(' vs 'C'."
            )
        messages = [
            {
                "role": "system",
                "content": _CROP_OCR_SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": prompt,
                "images": [b64],
            },
        ]
        options = {
            "temperature": 0.0,
            "num_predict": 420,
        }

    body: dict[str, Any] = {
        "model": resolved_model,
        "stream": False,
        "keep_alive": 0 if unload_after else "2m",
        "options": options,
        "messages": messages,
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
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        if raise_on_error:
            raise RuntimeError(format_ollama_http_error(resolved_model, exc.code, err_body)) from exc
        return None, resolved_model
    except TimeoutError as exc:
        if raise_on_error:
            raise RuntimeError(
                f"Ollama model '{resolved_model}' timed out after {int(timeout)}s while reading this crop."
            ) from exc
        return None, resolved_model
    except (urllib.error.URLError, json.JSONDecodeError, OSError) as exc:
        if raise_on_error:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, TimeoutError):
                raise RuntimeError(
                    f"Ollama model '{resolved_model}' timed out after {int(timeout)}s while reading this crop."
                ) from exc
            raise RuntimeError(
                f"Could not reach local Ollama for '{resolved_model}' ({reason}). Ensure Ollama is running."
            ) from exc
        return None, resolved_model

    if isinstance(raw, dict) and raw.get("error"):
        if raise_on_error:
            raise RuntimeError(format_ollama_http_error(resolved_model, 500, json.dumps(raw)))
        return None, resolved_model

    content = str((raw.get("message") or {}).get("content") or "")
    cleaned = _clean_crop_transcription(content, label)
    if not cleaned:
        if raise_on_error:
            raise RuntimeError(f"Ollama model '{resolved_model}' returned an empty transcription for this crop.")
        return None, resolved_model
    return cleaned, resolved_model


def apply_crop_text_to_item(doc: DoclingDocument, item: Any, new_text: str) -> bool:
    """Update a DoclingDocument item in-place with refined text, collapsing any old inline group cleanly."""
    if item is None or not isinstance(item, (TextItem, SectionHeaderItem, TitleItem, ListItem, FormulaItem)):
        return False

    child_refs = list(getattr(item, "children", None) or [])
    if child_refs:
        child_nodes = []
        for cref in child_refs:
            try:
                child_nodes.append(cref.resolve(doc))
            except Exception:
                pass
        if child_nodes:
            try:
                doc.delete_items(node_items=child_nodes)
            except Exception:
                item.children = []

    item.text = new_text
    return True


def refine_document_crops(
    doc: DoclingDocument,
    *,
    pages_dir: Path,
    model: str = "auto",
    target_refs: list[str] | None = None,
    max_crops: int = 8,
) -> dict[str, Any]:
    """Detect suspicious blocks (or use target_refs) and refine them from high-res page crops."""
    resolved_model = pick_best_crop_vlm(model)
    flagged = detect_suspicious_blocks(doc)
    flagged_by_ref = {f["self_ref"]: f for f in flagged if f.get("self_ref")}

    if target_refs is not None:
        stream_by_ref = {e["self_ref"]: e for e in _iter_semantic_stream(doc) if e.get("self_ref")}
        candidates: list[dict[str, Any]] = []
        for ref in target_refs:
            if ref in flagged_by_ref:
                candidates.append(flagged_by_ref[ref])
            elif ref in stream_by_ref:
                e = stream_by_ref[ref]
                candidates.append(
                    {
                        "self_ref": ref,
                        "page_no": e["page_no"],
                        "label": e["label"],
                        "current_text": e["text"],
                        "reasons": ["Manual crop re-read"],
                        "priority": 100,
                    }
                )
    else:
        # Sort by priority descending to pick up to max_crops, then restore reading order
        ranked = sorted(enumerate(flagged), key=lambda pair: (-pair[1]["priority"], pair[0]))
        chosen_indices = {idx for idx, _ in ranked[: max(1, max_crops)]}
        candidates = [f for idx, f in enumerate(flagged) if idx in chosen_indices]

    if not candidates or not resolved_model:
        return {
            "flagged_count": len(flagged),
            "refined_count": 0,
            "model_used": resolved_model,
            "changes": [],
        }

    # Resolve Python item objects & crop images BEFORE mutating the tree, because
    # doc.delete_items() re-indexes subsequent '#/texts/N' self_ref strings.
    initial_lookup = _build_ref_lookup(doc)
    prepared: list[tuple[dict[str, Any], Any, Image.Image, int]] = []
    for cand in candidates:
        item_obj = initial_lookup.get(cand["self_ref"])
        if item_obj is None:
            continue
        cropped = crop_refs_from_page(doc, [cand["self_ref"]], pages_dir)
        if cropped is None:
            continue
        crop_img, pno, _ = cropped
        prepared.append((cand, item_obj, crop_img, pno))

    changes: list[dict[str, Any]] = []
    for pos, (cand, item_obj, crop_img, pno) in enumerate(prepared):
        is_last = pos == len(prepared) - 1
        new_text, _ = transcribe_crop_with_ollama(
            crop_img,
            label=cand["label"],
            model=resolved_model,
            unload_after=is_last,
        )
        if not new_text:
            continue
        # For formulas, skip applying if the new output itself has broken LaTeX balance while the old one didn't
        if cand["label"] == "formula" and _check_latex_balance(new_text) and not _check_latex_balance(_clean_latex_formula(cand["current_text"])):
            continue

        if new_text != cand["current_text"] and apply_crop_text_to_item(doc, item_obj, new_text):
            changes.append(
                {
                    "self_ref": getattr(item_obj, "self_ref", cand["self_ref"]),
                    "page_no": pno,
                    "label": cand["label"],
                    "before": cand["current_text"],
                    "after": new_text,
                    "reasons": cand["reasons"],
                }
            )

    return {
        "flagged_count": len(flagged),
        "refined_count": len(changes),
        "model_used": resolved_model,
        "changes": changes,
    }
