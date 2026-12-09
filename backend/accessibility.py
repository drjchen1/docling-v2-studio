"""WCAG 2.2 AA auditing, deterministic auto-remediation, and context-grounded figure enrichment."""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

from docling_core.types.doc import DoclingDocument, TableCell, TableData
from docling_core.types.doc.document import (
    DescriptionMetaField,
    FormulaItem,
    ListItem,
    PictureClassificationMetaField,
    PictureClassificationPrediction,
    PictureItem,
    PictureMeta,
    SectionHeaderItem,
    SummaryMetaField,
    TableItem,
    TabularChartMetaField,
    TextItem,
    TitleItem,
)
from PIL import Image

from backend.exporters import (
    _clean_latex_formula,
    _label_name,
    _safe_text,
    inline_fragments,
    inline_group_parent,
    join_inline_fragments,
)

def _resolve_ollama_base_url() -> str:
    raw = (os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434").strip().rstrip("/")
    if not raw.startswith(("http://", "https://")):
        raw = f"http://{raw}"
    # Map 0.0.0.0 bind address to loopback client target
    raw = raw.replace("://0.0.0.0", "://127.0.0.1")
    return raw


OLLAMA_BASE_URL = _resolve_ollama_base_url()
_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

CHART_CLASS_NAMES = {
    "bar_chart",
    "stacked_bar_chart",
    "line_chart",
    "scatter_plot",
    "scatter_chart",
    "pie_chart",
    "box_plot",
    "heatmap",
    "other_chart",
}

_VISION_MODEL_HINTS = (
    "qwen3.5",
    "qwen3-vl",
    "qwen2.5vl",
    "qwen2-vl",
    "glm-ocr",
    "glmocr",
    "paddleocr",
    "ovisocr",
    "got-ocr",
    "olmocr",
    "lightonocr",
    "lighton-ocr",
    "moon-ocr",
    "granite-vision",
    "granite3.2-vision",
    "gemma4",
    "gemma3",
    "minicpm-v",
    "llava",
    "pixtral",
    "internvl",
)

_PURE_OCR_MODEL_RE = re.compile(
    r"(?:^|[-_:/])(?:glm-?ocr|paddleocr|ovisocr|got-?ocr|olmocr|dots[-_.]?ocr|lighton-?ocr(?:-?\d+)?|moon-?ocr)\b",
    re.IGNORECASE,
)

# Digest-keyed cache so POST /api/show is called at most once per pulled Ollama model version:
# maps cache_key -> (capabilities_set, broken_error_or_None)
_OLLAMA_SHOW_CACHE: dict[str, tuple[set[str], str | None]] = {}


def is_pure_ocr_model(model_name: str, family: str = "") -> bool:
    """Return True for dedicated OCR decoders (e.g. glm-ocr) that use task prefixes rather than chat/JSON."""
    return bool(_PURE_OCR_MODEL_RE.search(model_name or "") or _PURE_OCR_MODEL_RE.search(family or ""))


def format_ollama_http_error(model_name: str, status_code: int, raw_body: str) -> str:
    """Turn raw Ollama HTTP error payloads into clear, actionable messages for Studio users."""
    err_text = (raw_body or "").strip()
    if err_text:
        try:
            parsed = json.loads(err_text)
            if isinstance(parsed, dict) and parsed.get("error"):
                err_text = str(parsed["error"]).strip()
        except Exception:
            pass
    low_err = err_text.lower()
    if (
        "unsupported file type [123 34" in low_err
        or ("mmproj" in low_err and "unsupported file type" in low_err)
        or ("read gguf metadata" in low_err and "[123 34" in low_err)
    ):
        return (
            f"Ollama model '{model_name}' failed to load (HTTP {status_code}): invalid vision projector (mmproj) "
            "in the pulled hf.co manifest (Hugging Face attached a non-GGUF signature/JSON file instead of "
            "mmproj-*.gguf). Import with a local Modelfile pairing both .gguf files, or choose another vision model."
        )
    if err_text:
        return f"Ollama model '{model_name}' failed (HTTP {status_code}): {err_text}"
    return f"Ollama model '{model_name}' failed with HTTP {status_code}."


def probe_ollama_model(
    model_name: str,
    *,
    digest: str = "",
    timeout: float = 1.8,
) -> tuple[set[str], str | None]:
    """Query Ollama /api/show for (capabilities, broken_error). Caches per model digest."""
    clean_name = (model_name or "").strip()
    if not clean_name:
        return set(), None
    base_url = _resolve_ollama_base_url()
    cache_key = f"{base_url}::{clean_name}::{digest}"
    if cache_key in _OLLAMA_SHOW_CACHE:
        caps, err = _OLLAMA_SHOW_CACHE[cache_key]
        return set(caps), err
    # Also check name-only cache entry when caller doesn't have digest (e.g. during inference)
    name_prefix = f"{base_url}::{clean_name}::"
    if not digest:
        for k, (cached_caps, cached_err) in _OLLAMA_SHOW_CACHE.items():
            if k.startswith(name_prefix):
                return set(cached_caps), cached_err

    req = urllib.request.Request(
        f"{base_url}/api/show",
        data=json.dumps({"model": clean_name}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with _LOCAL_OPENER.open(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return set(), None
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        err_msg = format_ollama_http_error(clean_name, exc.code, err_body)
        if digest:
            _OLLAMA_SHOW_CACHE[cache_key] = (set(), err_msg)
        return set(), err_msg
    except Exception:
        return set(), None

    caps = {str(c).strip().lower() for c in (payload.get("capabilities") or []) if str(c).strip()}
    model_info = payload.get("model_info") or {}
    if isinstance(model_info, dict):
        if any(".vision." in str(k).lower() or "mmproj" in str(k).lower() for k in model_info.keys()):
            caps.add("vision")

    if caps:
        _OLLAMA_SHOW_CACHE[cache_key] = (set(caps), None)
    return caps, None


def get_ollama_model_capabilities(
    model_name: str,
    *,
    digest: str = "",
    timeout: float = 1.8,
) -> set[str]:
    """Query Ollama /api/show for exact model capabilities ('vision', 'thinking', 'embedding', 'completion')."""
    caps, _ = probe_ollama_model(model_name, digest=digest, timeout=timeout)
    return caps


def model_supports_thinking(model_name: str) -> bool:
    """Return True only if the Ollama model supports the 'think' API parameter."""
    caps = get_ollama_model_capabilities(model_name)
    if caps:
        return "thinking" in caps
    low = (model_name or "").lower()
    return any(h in low for h in ("qwen3", "deepseek-r1", "qwq", "cogito", "lightonocr-3", "lighton-ocr-3", "moon-ocr"))

_CLICHE_ALT_PREFIX_RE = re.compile(
    r"^(?:an?\s+)?(?:image|picture|photo|photograph|graphic|screenshot|drawing|illustration)\s+(?:of|showing|depicting)\s+",
    re.IGNORECASE,
)

_PLACEHOLDER_ALT_RE = re.compile(
    r"^(?:extracted\s+figure(?:\s+\d+)?(?:\s+from\s+page\s+\d+)?(?:\s*\([^)]*\))?|figure\s*\d*|image|picture|diagram|graph)$",
    re.IGNORECASE,
)

_HEADING_AMP_GLITCH_RE = re.compile(r"(?<=[A-Za-z0-9)])\s*(?:ζ|\\xi|\$\\xi\$|\\\(\\xi\\\))\s*(?=[A-Z0-9(])")

_GREEK_SPOKEN = {
    r"\alpha": "alpha",
    r"\beta": "beta",
    r"\gamma": "gamma",
    r"\delta": "delta",
    r"\epsilon": "epsilon",
    r"\varepsilon": "epsilon",
    r"\zeta": "zeta",
    r"\eta": "eta",
    r"\theta": "theta",
    r"\lambda": "lambda",
    r"\mu": "mu",
    r"\nu": "nu",
    r"\xi": "xi",
    r"\pi": "pi",
    r"\rho": "rho",
    r"\sigma": "sigma",
    r"\tau": "tau",
    r"\phi": "phi",
    r"\varphi": "phi",
    r"\chi": "chi",
    r"\psi": "psi",
    r"\omega": "omega",
    r"\Delta": "Delta",
    r"\Gamma": "Gamma",
    r"\Lambda": "Lambda",
    r"\Omega": "Omega",
    r"\Phi": "Phi",
    r"\Pi": "Pi",
    r"\Sigma": "Sigma",
    r"\Theta": "Theta",
}

_SYMBOL_SPOKEN = {
    r"\infty": "infinity",
    r"\to": "->",
    r"\rightarrow": "->",
    r"\Rightarrow": "=>",
    r"\leftarrow": "<-",
    r"\leq": "<=",
    r"\le": "<=",
    r"\geq": ">=",
    r"\ge": ">=",
    r"\neq": "!=",
    r"\ne": "!=",
    r"\approx": "≈",
    r"\pm": "±",
    r"\times": "×",
    r"\cdot": "·",
    r"\partial": "∂",
    r"\nabla": "∇",
    r"\in": "in",
    r"\forall": "for all",
    r"\exists": "there exists",
}


def latex_to_spoken_plain_text(raw: str) -> str:
    """Convert LaTeX snippets and delimiters into clean plain text safe for img[alt] and aria-label."""
    if not raw:
        return ""
    text = raw.strip()
    # Strip math delimiters
    text = re.sub(r"\$\$([\s\S]*?)\$\$", r"\1", text)
    text = re.sub(r"\\\[([\s\S]*?)\\\]", r"\1", text)
    text = re.sub(r"\\\(([\s\S]*?)\\\)", r"\1", text)
    text = re.sub(r"\$([^$\n]+?)\$", r"\1", text)

    # Common structural constructs (flatten inner sub/superscripts inside the loop so \sqrt{1+x^{2}} resolves cleanly)
    for _ in range(4):
        text = re.sub(r"\^\{([^{}]+)\}", lambda m: f"^{m.group(1)}" if len(m.group(1)) == 1 else f"^({m.group(1)})", text)
        text = re.sub(r"_\{([^{}]+)\}", lambda m: f"_{m.group(1)}" if len(m.group(1)) <= 2 else f"_({m.group(1)})", text)
        text = re.sub(r"\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"(\1)/(\2)", text)
        text = re.sub(r"\\sqrt\s*\{([^{}]*)\}", r"sqrt(\1)", text)
        text = re.sub(r"\\vec\s*\{([^{}]*)\}", r"vector \1", text)
        text = re.sub(r"\\hat\s*\{([^{}]*)\}", r"\1-hat", text)
        text = re.sub(r"\\bar\s*\{([^{}]*)\}", r"\1-bar", text)
        text = re.sub(r"\\(?:text|mathrm|mathbf|mathcal)\s*\{([^{}]*)\}", r"\1", text)
        text = re.sub(r"\\boxed\s*\{([^{}]*)\}", r"\1", text)

    text = re.sub(r"\\int_([A-Za-z0-9()+-]+)\^([A-Za-z0-9()+-]+)", r"integral from \1 to \2 of ", text)
    text = re.sub(r"\\sum_([A-Za-z0-9()+-]+)\^([A-Za-z0-9()+-]+)", r"sum from \1 to \2 of ", text)
    text = text.replace(r"\left", "").replace(r"\right", "")
    text = text.replace(r"\bigl", "").replace(r"\bigr", "")

    for cmd, word in _GREEK_SPOKEN.items():
        text = re.sub(re.escape(cmd) + r"(?![A-Za-z])", word, text)
    for cmd, sym in _SYMBOL_SPOKEN.items():
        text = re.sub(re.escape(cmd) + r"(?![A-Za-z])", f" {sym} ", text)

    text = re.sub(r"\\[a-zA-Z]+", "", text)
    text = text.replace("{", "").replace("}", "").replace("$", "")

    text = _CLICHE_ALT_PREFIX_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    if text:
        text = text[0].upper() + text[1:]
    return text


def has_raw_latex_in_alt(alt: str) -> bool:
    """Return True if an img[alt] string still contains raw LaTeX delimiters or commands."""
    if not alt:
        return False
    if "$" in alt or r"\(" in alt or r"\[" in alt:
        return True
    return bool(re.search(r"\\(?:frac|sqrt|int|sum|begin|vec|lambda|alpha|beta|theta|rightarrow|leq|geq)\b", alt))


def detect_local_vision_models(timeout: float = 2.5) -> list[dict[str, Any]]:
    """Query local Ollama daemon for vision-capable models suitable for figure/crop enrichment.

    Uses a 2.5s timeout so swapped-out Ollama daemons on 8 GB Macs have time to wake up,
    while closed loopback ports still fail instantaneously via TCP RST.
    """
    base_url = _resolve_ollama_base_url()
    req = urllib.request.Request(f"{base_url}/api/tags", method="GET")
    try:
        with _LOCAL_OPENER.open(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []

    models: list[dict[str, Any]] = []
    for entry in payload.get("models") or []:
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        low = name.lower()
        digest = str(entry.get("digest") or "")
        details = entry.get("details") or {}
        family = str(details.get("family") or "").lower()
        families = [str(f).lower() for f in (details.get("families") or [])]
        if family and family not in families:
            families.append(family)

        caps, probe_err = probe_ollama_model(name, digest=digest)
        if probe_err:
            # Skip corrupt/incompatible Ollama manifests so Auto and healthy dropdowns never select them
            continue
        has_vision_cap = "vision" in caps
        has_vision_heuristic = any(
            ("clip" in f or "vl" in f or "vision" in f or "mllama" in f or "qwen3" in f or "gemma4" in f or "ocr" in f)
            for f in families
        ) or any(h in low for h in _VISION_MODEL_HINTS)

        # Trust explicit /api/show capabilities when available; fall back to heuristics otherwise
        is_vision = has_vision_cap if caps else has_vision_heuristic
        if not is_vision:
            continue

        pure_ocr = is_pure_ocr_model(name, family)
        size_bytes = int(entry.get("size") or 0)
        size_gb = round(size_bytes / (1024**3), 2) if size_bytes else None

        # Prefer compact MLX / <= 4.2 GB models on 8 GB Macs
        priority = 50
        if "qwen3.5:0.8b" in low:
            priority = 1
        elif "glm-ocr" in low or pure_ocr:
            priority = 2
        elif "qwen2.5vl:3b" in low or "qwen3-vl:4b" in low or "granite-vision" in low:
            priority = 3
        elif "qwen3.5:4b" in low or ("gemma4" in low and (size_gb is None or size_gb <= 4.8)):
            priority = 4
        elif size_gb is not None and size_gb <= 4.5:
            priority = 6

        models.append(
            {
                "id": name,
                "name": name,
                "size_gb": size_gb,
                "priority": priority,
                "is_ocr_specialist": pure_ocr,
                "capabilities": sorted(caps) if caps else ["vision"],
                "recommended_8gb": bool(size_gb is None or size_gb <= 4.5),
            }
        )

    models.sort(key=lambda m: (m["priority"], m["size_gb"] or 99.0, m["id"]))
    for m in models:
        m.pop("priority", None)
    return models


def detect_broken_ollama_models(timeout: float = 2.5) -> list[dict[str, Any]]:
    """Return local Ollama models whose /api/show metadata check failed (e.g. corrupt hf.co mmproj manifest)."""
    base_url = _resolve_ollama_base_url()
    req = urllib.request.Request(f"{base_url}/api/tags", method="GET")
    try:
        with _LOCAL_OPENER.open(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []

    broken: list[dict[str, Any]] = []
    for entry in payload.get("models") or []:
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        digest = str(entry.get("digest") or "")
        _, probe_err = probe_ollama_model(name, digest=digest)
        if not probe_err:
            continue
        size_bytes = int(entry.get("size") or 0)
        size_gb = round(size_bytes / (1024**3), 2) if size_bytes else None
        broken.append(
            {
                "id": name,
                "name": name,
                "size_gb": size_gb,
                "error": probe_err,
            }
        )
    return broken


def _iter_semantic_stream(doc: DoclingDocument) -> list[dict[str, Any]]:
    """Flatten DoclingDocument into reading-order blocks with inline groups merged."""
    table_group_refs: set[str] = set()
    for tbl in doc.tables:
        for cell in tbl.data.table_cells:
            cref = getattr(getattr(cell, "ref", None), "cref", None)
            if cref:
                table_group_refs.add(cref)

    consumed: set[str] = set()
    stream: list[dict[str, Any]] = []
    last_pno = 1

    for item, level in doc.iterate_items():
        if getattr(getattr(item, "parent", None), "cref", None) in table_group_refs:
            continue
        ref = getattr(item, "self_ref", None)
        if ref in consumed:
            continue
        item = inline_group_parent(item, doc) or item
        ref = getattr(item, "self_ref", None)
        if ref in consumed:
            continue

        provs = getattr(item, "prov", None) or []
        if provs:
            pno = int(provs[0].page_no)
            last_pno = pno
        else:
            pno = last_pno

        label = _label_name(item)
        text = _safe_text(getattr(item, "text", ""))
        inline_math: list[str] = []
        fragments, inline_refs = inline_fragments(item, doc)
        if fragments:
            consumed.update(inline_refs)
            text = join_inline_fragments(fragments, lambda t: t, lambda m: f"\\({m}\\)")
            inline_math = [m for is_m, m in fragments if is_m]
        else:
            # Also pick up $...$ or \(...\) already present in edited text
            for m in re.finditer(r"\$([^$\n]+?)\$|\\\(([\s\S]*?)\\\)", text):
                expr = (m.group(1) or m.group(2) or "").strip()
                if expr:
                    inline_math.append(expr)

        if ref:
            consumed.add(ref)

        stream.append(
            {
                "item": item,
                "self_ref": ref,
                "page_no": pno,
                "label": label,
                "level": int(getattr(item, "level", level) or 1),
                "text": text,
                "inline_math": inline_math,
            }
        )
    return stream


def collect_figure_context(doc: DoclingDocument, pic: PictureItem, window: int = 4) -> dict[str, Any]:
    """Gather surrounding caption, heading, prose, and equations for a PictureItem."""
    stream = _iter_semantic_stream(doc)
    pic_ref = getattr(pic, "self_ref", None)
    pic_idx = next((i for i, entry in enumerate(stream) if entry["self_ref"] == pic_ref), -1)

    pno = int(pic.prov[0].page_no) if getattr(pic, "prov", None) else (
        stream[pic_idx]["page_no"] if pic_idx >= 0 else 1
    )

    caption = ""
    try:
        caption = _safe_text(pic.caption_text(doc))
    except Exception:
        caption = ""

    section_heading = ""
    if pic_idx >= 0:
        for i in range(pic_idx - 1, -1, -1):
            entry = stream[i]
            if isinstance(entry["item"], (TitleItem, SectionHeaderItem)) or entry["label"] in ("title", "section_header"):
                if entry["text"]:
                    section_heading = entry["text"]
                    break

    nearby_text: list[str] = []
    nearby_formulas: list[str] = []

    if pic_idx >= 0:
        start = max(0, pic_idx - window)
        end = min(len(stream), pic_idx + window + 1)
        for i in range(start, end):
            if i == pic_idx:
                continue
            entry = stream[i]
            if entry["page_no"] != pno:
                continue
            txt = entry["text"].strip()
            if not txt or txt.lower() == "other":
                continue
            if not caption and abs(i - pic_idx) == 1 and re.match(r"^(?:figure|fig\.?)\s*\d*\s*[:.-]", txt, re.IGNORECASE):
                caption = txt
                continue
            if isinstance(entry["item"], FormulaItem) or entry["label"] == "formula":
                cleaned = _clean_latex_formula(txt)
                if cleaned and cleaned not in nearby_formulas:
                    nearby_formulas.append(cleaned)
            elif entry["label"] not in ("picture", "table"):
                nearby_text.append(txt)
                for m in entry["inline_math"]:
                    if m not in nearby_formulas:
                        nearby_formulas.append(m)

    return {
        "page_no": pno,
        "caption": caption,
        "section_heading": section_heading,
        "nearby_text": nearby_text[:4],
        "nearby_formulas": nearby_formulas[:5],
    }


def _load_picture_pil(pic: PictureItem, doc: DoclingDocument, pic_index: int, figures_dir: Path | None) -> Image.Image | None:
    """Resolve a PictureItem's cropped PIL image from memory or saved figures directory."""
    try:
        pil = pic.get_image(doc)
        if pil is not None:
            return pil.convert("RGB")
    except Exception:
        pass

    if figures_dir is not None:
        candidate = figures_dir / f"fig_{pic_index:03d}.png"
        if candidate.is_file():
            try:
                with Image.open(candidate) as im:
                    return im.convert("RGB")
            except Exception:
                return None
    return None


def classify_figure(
    pil_img: Image.Image | None,
    context: dict[str, Any],
    existing_cls: str = "",
) -> tuple[str, float, bool]:
    """Classify a figure into hand-drawn vs. computer chart categories using context + image stats."""
    # Respect specific Docling classifier labels when already present
    norm_existing = existing_cls.split("(")[0].strip().lower().replace(" ", "_")
    if norm_existing and norm_existing not in ("other", "picture", "natural_image", "photograph"):
        return norm_existing, 0.88, norm_existing in CHART_CLASS_NAMES

    combined_text = " ".join(
        [
            context.get("caption") or "",
            context.get("section_heading") or "",
            " ".join(context.get("nearby_text") or []),
        ]
    ).lower()

    # Check explicit chart type cues first
    explicit_chart: str | None = None
    if any(w in combined_text for w in ("bar chart", "histogram", "bar graph")):
        explicit_chart = "bar_chart"
    elif any(w in combined_text for w in ("pie chart", "donut chart")):
        explicit_chart = "pie_chart"
    elif any(w in combined_text for w in ("scatter plot", "scatterplot")):
        explicit_chart = "scatter_plot"
    elif any(w in combined_text for w in ("heatmap", "contour plot")):
        explicit_chart = "heatmap"

    # Lightweight pixel statistics to separate digital charts from scanned ink sketches
    digital_score = 0
    if pil_img is not None:
        thumb = pil_img.resize((128, 128))
        pixels = list(thumb.getdata())
        total = max(1, len(pixels))
        pure_white = 0
        saturated = 0
        hue_buckets: set[int] = set()
        for r, g, b in pixels:
            mx = max(r, g, b)
            mn = min(r, g, b)
            if r >= 250 and g >= 250 and b >= 250:
                pure_white += 1
            if mx - mn >= 45 and mx >= 70:
                saturated += 1
                hue_buckets.add((r // 64, g // 64, b // 64))
        white_ratio = pure_white / total
        sat_ratio = saturated / total
        if white_ratio > 0.72 and sat_ratio > 0.035 and len(hue_buckets) >= 2:
            digital_score += 2
        elif sat_ratio > 0.08 and len(hue_buckets) >= 3:
            digital_score += 2

    if explicit_chart:
        return explicit_chart, 0.84, True

    math_graph_cues = (
        "shaded area",
        "phase portrait",
        "trajectory",
        "trajectories",
        "manifold",
        "parabola",
        "tangent",
        "asymptot",
        "curve",
        "integral",
        "slope field",
        "axis",
        "axes",
        "graph of",
        "plot of",
        "interval",
    )
    diagram_cues = (
        "circuit",
        "free-body",
        "schematic",
        "flowchart",
        "tree",
        "triangle",
        "vector",
        "geometry",
        "state diagram",
    )

    if digital_score >= 2:
        if any(w in combined_text for w in ("bar", "frequency", "count")):
            return "bar_chart", 0.76, True
        if any(w in combined_text for w in ("scatter", "sample")):
            return "scatter_plot", 0.75, True
        return "line_chart", 0.76, True

    if any(w in combined_text for w in math_graph_cues) or context.get("nearby_formulas"):
        return "hand_drawn_graph", 0.82, False
    if any(w in combined_text for w in diagram_cues):
        return "hand_drawn_diagram", 0.78, False
    return "hand_drawn_diagram", 0.68, False


def humanize_classification(class_name: str) -> str:
    """Format an internal classification slug for display."""
    clean = class_name.split("(")[0].strip().replace("_", " ")
    return clean.title() if clean else "Diagram"


def synthesize_context_figure_accessibility(
    context: dict[str, Any],
    class_name: str,
    fig_index: int,
) -> tuple[str, str]:
    """Build plain-text short alt + MathJax-capable long description from Docling AST context."""
    kind_label = humanize_classification(class_name)
    caption = (context.get("caption") or "").strip()
    heading = (context.get("section_heading") or "").strip()
    formulas: list[str] = context.get("nearby_formulas") or []
    nearby_text: list[str] = context.get("nearby_text") or []

    # Strip leading "Figure 1:" when building alt so screen readers don't hear "Figure 1: Figure 1:"
    caption_core = re.sub(r"^(?:figure|fig\.?)\s*\d*\s*[:.-]\s*", "", caption, flags=re.IGNORECASE).strip()

    if caption_core:
        raw_alt = f"{kind_label}: {caption_core}"
    elif heading and formulas:
        raw_alt = f"{kind_label} illustrating {heading} for {formulas[0]}"
    elif heading:
        raw_alt = f"{kind_label} accompanying section {heading}"
    elif formulas:
        raw_alt = f"{kind_label} illustrating relation {formulas[0]}"
    else:
        raw_alt = f"{kind_label} for figure {fig_index} on page {context.get('page_no', 1)}"

    alt_plain = latex_to_spoken_plain_text(raw_alt)
    if len(alt_plain) > 165:
        alt_plain = alt_plain[:162].rstrip(" ,;:-") + "..."

    # Build a rich, structured long description using exact document notation
    desc_parts: list[str] = []
    if caption_core:
        # Convert any $...$ in caption_core to \(...\) for MathJax
        cap_mj = re.sub(r"\$([^$\n]+?)\$", r"\\(\1\\)", caption_core)
        desc_parts.append(f"{kind_label} captioned: {cap_mj.rstrip('.')}.")
    elif heading:
        desc_parts.append(f"{kind_label} appearing in section \"{latex_to_spoken_plain_text(heading)}\".")
    else:
        desc_parts.append(f"{kind_label} on page {context.get('page_no', 1)}.")

    if formulas:
        rendered_eqs = ", ".join(f"\\({f}\\)" for f in formulas[:3])
        desc_parts.append(f"Grounded in surrounding mathematical expressions: {rendered_eqs}.")

    if nearby_text:
        # Pick the most descriptive nearby sentence mentioning geometric/visual behavior
        best = nearby_text[-1]
        for cand in nearby_text:
            if any(k in cand.lower() for k in ("shaded", "line", "curve", "manifold", "area", "axis", "trajectory", "origin", "interval", "slope")):
                best = cand
                break
        best_mj = re.sub(r"\$([^$\n]+?)\$", r"\\(\1\\)", best)
        if best_mj and best_mj != caption:
            desc_parts.append(f"Related note context: {best_mj.rstrip('.')}.")

    long_desc = " ".join(desc_parts).strip()
    return alt_plain, long_desc


def _encode_image_for_vlm(pil_img: Image.Image, max_side: int = 960) -> str:
    w, h = pil_img.size
    if max(w, h) > max_side:
        scale = max_side / float(max(w, h))
        pil_img = pil_img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    buf = BytesIO()
    pil_img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _parse_json_object(raw_text: str) -> dict[str, Any] | None:
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", raw_text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(cleaned[start : end + 1])
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def describe_figure_with_ollama(
    pil_img: Image.Image,
    context: dict[str, Any],
    model: str,
    *,
    unload_after: bool = True,
    timeout: float = 75.0,
) -> dict[str, Any] | None:
    """Generate context-grounded WCAG alt text, long description, and chart table via local Ollama VLM."""
    b64 = _encode_image_for_vlm(pil_img)
    ctx_lines: list[str] = []
    if context.get("section_heading"):
        ctx_lines.append(f"Section heading: {context['section_heading']}")
    if context.get("caption"):
        ctx_lines.append(f"Figure caption: {context['caption']}")
    if context.get("nearby_formulas"):
        ctx_lines.append("Nearby equations: " + " ; ".join(context["nearby_formulas"][:4]))
    if context.get("nearby_text"):
        ctx_lines.append("Surrounding notes: " + " | ".join(context["nearby_text"][:3]))
    ctx_block = "\n".join(ctx_lines) or "No surrounding text available."

    prompt = (
        "You are an accessibility specialist creating WCAG 2.2 AA descriptions for STEM lecture notes.\n"
        "Use the surrounding note context so variable names, bounds, and equations match the author's notation.\n\n"
        f"{ctx_block}\n\n"
        "Return ONLY valid JSON with these keys:\n"
        '- "classification": one of ["hand_drawn_graph", "hand_drawn_diagram", "line_chart", "bar_chart", "scatter_plot", "pie_chart", "other_chart"]\n'
        '- "alt_text": 1 concise plain-text sentence (<= 150 chars) suitable for HTML img alt. '
        'Do NOT start with "Image of" or "Picture of", and do NOT use $ or LaTeX backslashes in alt_text.\n'
        '- "long_description": 2 to 4 clear sentences describing axes, labels, curves/bars/arrows, intercepts, shaded regions, or key trends. '
        "You MAY wrap inline math in \\( ... \\) here.\n"
        '- "chart_table": null for sketches/diagrams, OR {"title": "...", "headers": ["..."], "rows": [["..."]]} '
        "if this is a data chart/plot with readable numeric values."
    )

    body: dict[str, Any] = {
        "model": model,
        "stream": False,
        "format": "json",
        "keep_alive": 0 if unload_after else "2m",
        "options": {
            "temperature": 0.1,
            "num_predict": 600,
        },
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": [b64],
            }
        ],
    }
    if model_supports_thinking(model):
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
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None

    content = str((raw.get("message") or {}).get("content") or "")
    return _parse_json_object(content)


def _dict_to_table_data(chart_obj: dict[str, Any]) -> tuple[str | None, TableData] | None:
    """Convert {"title", "headers", "rows"} into a Docling TableData instance."""
    headers = [str(h).strip() for h in (chart_obj.get("headers") or []) if str(h).strip()]
    raw_rows = chart_obj.get("rows") or []
    if not headers or not isinstance(raw_rows, list) or not raw_rows:
        return None

    num_cols = len(headers)
    clean_rows: list[list[str]] = []
    for r in raw_rows[:30]:
        if not isinstance(r, list):
            continue
        padded = [str( r[c] ).strip() if c < len(r) else "" for c in range(num_cols)]
        if any(padded):
            clean_rows.append(padded)

    if not clean_rows:
        return None

    cells: list[TableCell] = []
    for c_idx, h_text in enumerate(headers):
        cells.append(
            TableCell(
                text=h_text,
                start_row_offset_idx=0,
                end_row_offset_idx=1,
                start_col_offset_idx=c_idx,
                end_col_offset_idx=c_idx + 1,
                column_header=True,
                row_header=False,
            )
        )
    for r_idx, row in enumerate(clean_rows, start=1):
        for c_idx, val in enumerate(row):
            cells.append(
                TableCell(
                    text=val,
                    start_row_offset_idx=r_idx,
                    end_row_offset_idx=r_idx + 1,
                    start_col_offset_idx=c_idx,
                    end_col_offset_idx=c_idx + 1,
                    column_header=False,
                    row_header=(c_idx == 0 and num_cols > 1),
                )
            )

    title = str(chart_obj.get("title") or "").strip() or None
    return title, TableData(num_rows=1 + len(clean_rows), num_cols=num_cols, table_cells=cells)


def enrich_document_figures(
    doc: DoclingDocument,
    *,
    mode: Literal["context", "vlm", "off"] = "context",
    vlm_model: str = "auto",
    target_ref: str | None = None,
    figures_dir: Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Populate PictureItem.meta (classification, short alt summary, long description, chart table)."""
    if mode == "off" or not doc.pictures:
        return {"enriched": 0, "mode_used": "off", "model_used": None}

    resolved_model: str | None = None
    if mode == "vlm":
        available = detect_local_vision_models()
        general_vlms = [m for m in available if not m.get("is_ocr_specialist")]
        if vlm_model and vlm_model != "auto":
            resolved_model = vlm_model
        elif general_vlms:
            resolved_model = general_vlms[0]["id"]
        elif available:
            resolved_model = available[0]["id"]

    targets = [
        (idx, pic)
        for idx, pic in enumerate(doc.pictures, start=1)
        if target_ref is None or getattr(pic, "self_ref", None) == target_ref
    ]

    enriched_count = 0
    used_vlm_any = False

    for pos, (idx, pic) in enumerate(targets):
        is_last = pos == len(targets) - 1
        ctx = collect_figure_context(doc, pic)
        pil_img = _load_picture_pil(pic, doc, idx, figures_dir)

        existing_cls = ""
        if pic.meta and pic.meta.classification and pic.meta.classification.predictions:
            existing_cls = pic.meta.classification.predictions[0].class_name or ""
        else:
            for ann in getattr(pic, "annotations", None) or []:
                preds = getattr(ann, "predicted_classes", None) or []
                if preds:
                    existing_cls = getattr(preds[0], "class_name", "") or ""
                    break

        cls_name, cls_conf, _ = classify_figure(pil_img, ctx, existing_cls=existing_cls)
        ctx_alt, ctx_long = synthesize_context_figure_accessibility(ctx, cls_name, idx)

        meta = pic.meta or PictureMeta()
        existing_alt = _safe_text(getattr(meta.summary, "text", "")) if meta.summary else ""
        existing_long = _safe_text(getattr(meta.description, "text", "")) if meta.description else ""
        if not existing_long:
            for ann in getattr(pic, "annotations", None) or []:
                if getattr(ann, "text", None):
                    existing_long = _safe_text(ann.text)
                    break

        vlm_result: dict[str, Any] | None = None
        if mode == "vlm" and resolved_model and pil_img is not None:
            vlm_result = describe_figure_with_ollama(
                pil_img,
                ctx,
                resolved_model,
                unload_after=is_last,
            )

        if vlm_result:
            used_vlm_any = True
            vlm_cls = str(vlm_result.get("classification") or "").strip().lower().replace(" ", "_")
            if vlm_cls:
                cls_name = vlm_cls
                cls_conf = 0.9
            raw_alt = str(vlm_result.get("alt_text") or "").strip()
            alt_final = latex_to_spoken_plain_text(raw_alt) if raw_alt else ctx_alt
            long_final = str(vlm_result.get("long_description") or "").strip() or ctx_long
            creator = f"ollama:{resolved_model}"

            meta.classification = PictureClassificationMetaField(
                predictions=[
                    PictureClassificationPrediction(
                        class_name=cls_name,
                        confidence=cls_conf,
                        created_by=creator,
                    )
                ]
            )
            meta.summary = SummaryMetaField(text=alt_final, confidence=0.9, created_by=creator)
            meta.description = DescriptionMetaField(text=long_final, confidence=0.9, created_by=creator)

            chart_raw = vlm_result.get("chart_table")
            if isinstance(chart_raw, dict):
                parsed_tbl = _dict_to_table_data(chart_raw)
                if parsed_tbl is not None:
                    tbl_title, tbl_data = parsed_tbl
                    meta.tabular_chart = TabularChartMetaField(
                        title=tbl_title,
                        chart_data=tbl_data,
                        confidence=0.85,
                        created_by=creator,
                    )
            enriched_count += 1
        else:
            creator = "docling-context-ast"
            if overwrite or not (meta.classification and meta.classification.predictions):
                meta.classification = PictureClassificationMetaField(
                    predictions=[
                        PictureClassificationPrediction(
                            class_name=cls_name,
                            confidence=cls_conf,
                            created_by=creator,
                        )
                    ]
                )
            if overwrite or not existing_alt or _PLACEHOLDER_ALT_RE.match(existing_alt) or has_raw_latex_in_alt(existing_alt):
                meta.summary = SummaryMetaField(text=ctx_alt, confidence=0.75, created_by=creator)
            if overwrite or not existing_long or len(existing_long) < 25:
                meta.description = DescriptionMetaField(text=ctx_long, confidence=0.75, created_by=creator)
            enriched_count += 1

        pic.meta = meta

    return {
        "enriched": enriched_count,
        "mode_used": "vlm" if used_vlm_any else "context",
        "model_used": resolved_model if used_vlm_any else None,
    }


def _check_latex_balance(expr: str) -> str | None:
    """Return a short human-readable LaTeX error if braces or environments are unbalanced."""
    if not expr:
        return None
    if "[illegible]" in expr.lower():
        return "Contains [illegible] placeholder inside math expression."
    # Check unescaped curly braces
    depth = 0
    i = 0
    while i < len(expr):
        ch = expr[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return "Extra closing brace '}' in LaTeX formula."
        i += 1
    if depth > 0:
        return f"Unclosed '{{' brace ({depth} missing '}}') in LaTeX formula."

    begins = re.findall(r"\\begin\{([a-zA-Z*]+)\}", expr)
    ends = re.findall(r"\\end\{([a-zA-Z*]+)\}", expr)
    if begins != ends:
        return f"Mismatched LaTeX environments: begin={begins} vs end={ends}."
    return None


def audit_wcag_compliance(doc: DoclingDocument) -> dict[str, Any]:
    """Audit a DoclingDocument against WCAG 2.2 AA accessibility rules for STEM notes."""
    issues: list[dict[str, Any]] = []
    passed_checks = 0

    def _add_issue(
        *,
        criterion: str,
        severity: Literal["error", "warning"],
        page_no: int,
        self_ref: str | None,
        block_label: str,
        message: str,
        suggestion: str,
        auto_fixable: bool = False,
    ) -> None:
        issues.append(
            {
                "id": f"wcag-{len(issues) + 1}",
                "criterion": criterion,
                "severity": severity,
                "page_no": page_no,
                "self_ref": self_ref,
                "block_label": block_label,
                "message": message,
                "suggestion": suggestion,
                "auto_fixable": auto_fixable,
            }
        )

    stream = _iter_semantic_stream(doc)

    # 1. Document heading structure (WCAG 1.3.1 & 2.4.6)
    headings = [
        e for e in stream if isinstance(e["item"], (TitleItem, SectionHeaderItem)) or e["label"] in ("title", "section_header")
    ]
    if not headings and stream:
        _add_issue(
            criterion="2.4.6 Headings and Labels",
            severity="warning",
            page_no=1,
            self_ref=stream[0]["self_ref"],
            block_label=stream[0]["label"],
            message="Document has no section headings for screen-reader outline navigation.",
            suggestion="Mark the main topic or section titles as Heading blocks in the Ground Truth Editor.",
            auto_fixable=False,
        )
    else:
        passed_checks += 1
        prev_export_h = 1  # Document <h1> lives in standalone wrapper header
        for h in headings:
            item = h["item"]
            export_h = 2 if isinstance(item, TitleItem) or h["label"] == "title" else max(2, min(6, int(getattr(item, "level", 1) or 1) + 1))
            if export_h > prev_export_h + 1:
                _add_issue(
                    criterion="1.3.1 Info and Relationships",
                    severity="error",
                    page_no=h["page_no"],
                    self_ref=h["self_ref"],
                    block_label="section_header",
                    message=f"Skipped heading level (jumps from h{prev_export_h} to h{export_h}) at \"{h['text'][:48]}\".",
                    suggestion="Normalize heading hierarchy so levels increment sequentially without gaps.",
                    auto_fixable=True,
                )
            else:
                passed_checks += 1
            prev_export_h = export_h

            if _HEADING_AMP_GLITCH_RE.search(h["text"]):
                _add_issue(
                    criterion="2.4.6 Headings and Labels",
                    severity="warning",
                    page_no=h["page_no"],
                    self_ref=h["self_ref"],
                    block_label=h["label"],
                    message=f"Heading contains probable OCR ampersand misread ('ζ' or '\\xi'): \"{h['text'][:60]}\".",
                    suggestion="Replace stray ζ/\\xi with '&' so screen readers announce the title accurately.",
                    auto_fixable=True,
                )

    # 2. Figures: short alt + long description + chart tables (WCAG 1.1.1)
    for idx, pic in enumerate(doc.pictures, start=1):
        pno = int(pic.prov[0].page_no) if getattr(pic, "prov", None) else 1
        ref = getattr(pic, "self_ref", f"#/pictures/{idx - 1}")
        meta = pic.meta
        alt = _safe_text(getattr(getattr(meta, "summary", None), "text", ""))
        long_desc = _safe_text(getattr(getattr(meta, "description", None), "text", ""))
        if not long_desc:
            for ann in getattr(pic, "annotations", None) or []:
                if getattr(ann, "text", None):
                    long_desc = _safe_text(ann.text)
                    break

        caption = ""
        try:
            caption = _safe_text(pic.caption_text(doc))
        except Exception:
            caption = ""

        effective_alt = alt or caption
        cls_name = ""
        if meta and meta.classification and meta.classification.predictions:
            cls_name = meta.classification.predictions[0].class_name or ""

        if not effective_alt or _PLACEHOLDER_ALT_RE.match(effective_alt):
            _add_issue(
                criterion="1.1.1 Non-text Content",
                severity="error",
                page_no=pno,
                self_ref=ref,
                block_label="picture",
                message=f"Figure {idx} is missing a meaningful accessible alt description.",
                suggestion="Run Figure Enrichment or enter a concise plain-text alt summary.",
                auto_fixable=True,
            )
        elif _CLICHE_ALT_PREFIX_RE.match(effective_alt):
            _add_issue(
                criterion="1.1.1 Non-text Content",
                severity="warning",
                page_no=pno,
                self_ref=ref,
                block_label="picture",
                message=f"Figure {idx} alt text starts with redundant 'Image/Picture of…' phrasing.",
                suggestion="Remove 'Image of' so screen readers do not announce 'graphic, Image of…'.",
                auto_fixable=True,
            )
        elif has_raw_latex_in_alt(effective_alt):
            _add_issue(
                criterion="1.1.1 Non-text Content",
                severity="warning",
                page_no=pno,
                self_ref=ref,
                block_label="picture",
                message=f"Figure {idx} alt attribute contains raw LaTeX syntax that screen readers read literally.",
                suggestion="Convert img[alt] to plain spoken notation and keep LaTeX inside the expandable long description.",
                auto_fixable=True,
            )
        else:
            passed_checks += 1

        if len(long_desc.strip()) < 30:
            _add_issue(
                criterion="1.1.1 Non-text Content",
                severity="warning",
                page_no=pno,
                self_ref=ref,
                block_label="picture",
                message=f"Figure {idx} lacks an expandable long visual description for complex STEM graphics.",
                suggestion="Enrich figures (Context or Local VLM) or add a visual description in the editor.",
                auto_fixable=True,
            )
        else:
            passed_checks += 1

        if cls_name in CHART_CLASS_NAMES:
            has_chart_table = bool(meta and meta.tabular_chart and meta.tabular_chart.chart_data)
            if not has_chart_table:
                _add_issue(
                    criterion="1.1.1 Non-text Content",
                    severity="warning",
                    page_no=pno,
                    self_ref=ref,
                    block_label="picture",
                    message=f"Figure {idx} is classified as a chart ({humanize_classification(cls_name)}) without a structured data table.",
                    suggestion="Click 'Enrich Figures (VLM)' to extract an accessible HTML data table from the chart.",
                    auto_fixable=False,
                )
            else:
                passed_checks += 1

    # 3. Tables: header cells (WCAG 1.3.1)
    for t_idx, tbl in enumerate(doc.tables, start=1):
        pno = int(tbl.prov[0].page_no) if getattr(tbl, "prov", None) else 1
        ref = getattr(tbl, "self_ref", f"#/tables/{t_idx - 1}")
        cells = tbl.data.table_cells or []
        has_headers = any(bool(getattr(c, "column_header", False) or getattr(c, "row_header", False)) for c in cells)
        if cells and not has_headers:
            _add_issue(
                criterion="1.3.1 Info and Relationships",
                severity="error",
                page_no=pno,
                self_ref=ref,
                block_label="table",
                message=f"Table {t_idx} has no header cells (<th scope='col'>), preventing screen-reader column announcements.",
                suggestion="Promote the top row to column headers via Auto-fix WCAG.",
                auto_fixable=True,
            )
        elif cells:
            passed_checks += 1

    # 4. Math & LaTeX parseability + stray figure 'Other' artifacts (WCAG 1.3.1 / 4.1.2)
    for idx, entry in enumerate(stream):
        item = entry["item"]
        txt = entry["text"].strip()
        if idx > 0 and stream[idx - 1]["label"] == "picture" and txt.lower() == "other":
            _add_issue(
                criterion="1.3.1 Info and Relationships",
                severity="warning",
                page_no=entry["page_no"],
                self_ref=entry["self_ref"],
                block_label=entry["label"],
                message="Spurious 'Other' label detected immediately below a figure.",
                suggestion="Remove the stray OCR classification artifact via Auto-fix WCAG.",
                auto_fixable=True,
            )
            continue

        if isinstance(item, FormulaItem) or entry["label"] == "formula":
            err = _check_latex_balance(_clean_latex_formula(txt))
            if err:
                _add_issue(
                    criterion="4.1.2 Name, Role, Value",
                    severity="error",
                    page_no=entry["page_no"],
                    self_ref=entry["self_ref"],
                    block_label="formula",
                    message=f"Display equation has LaTeX syntax issue ({err}) that breaks Assistive MathML.",
                    suggestion="Balance braces or environments in the Ground Truth Editor.",
                    auto_fixable="missing '}'" in err,
                )
            else:
                passed_checks += 1
        else:
            for expr in entry["inline_math"]:
                err = _check_latex_balance(expr)
                if err:
                    _add_issue(
                        criterion="4.1.2 Name, Role, Value",
                        severity="warning",
                        page_no=entry["page_no"],
                        self_ref=entry["self_ref"],
                        block_label=entry["label"],
                        message=f"Inline math '\\({expr[:36]}\\)' has syntax issue: {err}",
                        suggestion="Fix inline LaTeX delimiters/braces in the Ground Truth Editor.",
                        auto_fixable=False,
                    )
                    break

    errors = sum(1 for i in issues if i["severity"] == "error")
    warnings = sum(1 for i in issues if i["severity"] == "warning")
    auto_fixable_count = sum(1 for i in issues if i["auto_fixable"])
    total_checks = max(1, passed_checks + errors + warnings)
    penalty = errors * 14 + warnings * 5
    score = max(0, min(100, round(100 - (penalty * 100 / max(100, total_checks * 12)))))
    if errors == 0 and warnings == 0:
        score = 100
        status = "pass"
    elif errors == 0:
        score = max(80, min(97, 100 - warnings * 4))
        status = "needs_review"
    else:
        score = min(79, max(20, 100 - errors * 15 - warnings * 4))
        status = "fail"

    return {
        "standard": "WCAG 2.2 AA",
        "score": score,
        "status": status,
        "counts": {
            "errors": errors,
            "warnings": warnings,
            "passed": passed_checks,
            "auto_fixable": auto_fixable_count,
        },
        "issues": issues,
    }


def auto_remediate_wcag(
    doc: DoclingDocument,
    *,
    figures_dir: Path | None = None,
) -> dict[str, Any]:
    """Apply safe deterministic WCAG 2.2 AA remediations directly to a DoclingDocument."""
    fixes: list[str] = []

    # 1. Remove spurious standalone "Other" text blocks immediately following a PictureItem
    stream = _iter_semantic_stream(doc)
    to_delete: list[Any] = []
    for idx, entry in enumerate(stream):
        if (
            idx > 0
            and stream[idx - 1]["label"] == "picture"
            and isinstance(entry["item"], TextItem)
            and entry["text"].strip().lower() == "other"
        ):
            to_delete.append(entry["item"])
    if to_delete:
        try:
            doc.delete_items(node_items=to_delete)
            fixes.append(f"Removed {len(to_delete)} stray 'Other' OCR artifact(s) beneath figure(s).")
        except Exception:
            pass

    # 2. Normalize heading hierarchy & fix heading ampersand OCR glitches
    stream = _iter_semantic_stream(doc)
    prev_export_h = 1
    for entry in stream:
        item = entry["item"]
        if isinstance(item, TitleItem) or entry["label"] == "title":
            if isinstance(item, TitleItem) and item.text and _HEADING_AMP_GLITCH_RE.search(item.text):
                item.text = _HEADING_AMP_GLITCH_RE.sub(" & ", item.text)
                fixes.append("Repaired ampersand ('&') in document title.")
            prev_export_h = 2
        elif isinstance(item, SectionHeaderItem):
            if item.text and _HEADING_AMP_GLITCH_RE.search(item.text):
                item.text = _HEADING_AMP_GLITCH_RE.sub(" & ", item.text)
                fixes.append(f"Repaired ampersand ('&') in heading \"{item.text[:40]}\".")
            export_h = max(2, min(6, int(item.level or 1) + 1))
            if export_h > prev_export_h + 1:
                target_export_h = prev_export_h + 1
                item.level = max(1, target_export_h - 1)
                fixes.append(f"Normalized skipped heading level to h{target_export_h} at \"{entry['text'][:40]}\".")
                prev_export_h = target_export_h
            else:
                prev_export_h = export_h

    # 3. Promote top row of headerless tables to column_header=True
    for t_idx, tbl in enumerate(doc.tables, start=1):
        cells = tbl.data.table_cells or []
        if cells and not any(bool(getattr(c, "column_header", False) or getattr(c, "row_header", False)) for c in cells):
            promoted = 0
            for cell in cells:
                if (cell.start_row_offset_idx or 0) == 0:
                    cell.column_header = True
                    promoted += 1
            if promoted:
                fixes.append(f"Promoted {promoted} top-row cell(s) in Table {t_idx} to <th scope='col'> headers.")

    # 4. Balance trailing unclosed curly braces in display formulas (before figure context reads them)
    for item, _ in doc.iterate_items():
        if isinstance(item, FormulaItem) and item.text:
            cleaned = _clean_latex_formula(item.text)
            err = _check_latex_balance(cleaned)
            if err and "missing '}'" in err:
                m = re.search(r"\((\d+) missing '\}'\)", err)
                if m:
                    n_missing = int(m.group(1))
                    if 1 <= n_missing <= 3:
                        item.text = item.text.rstrip() + ("}" * n_missing)
                        fixes.append(f"Closed {n_missing} missing '}}' brace(s) in display equation.")

    # 5. Ensure every figure has clean plain-text alt + context-grounded long description
    if doc.pictures:
        before_missing = 0
        for pic in doc.pictures:
            meta = pic.meta
            alt = _safe_text(getattr(getattr(meta, "summary", None), "text", ""))
            long_d = _safe_text(getattr(getattr(meta, "description", None), "text", ""))
            if not alt or _PLACEHOLDER_ALT_RE.match(alt) or _CLICHE_ALT_PREFIX_RE.match(alt) or has_raw_latex_in_alt(alt) or len(long_d) < 30:
                before_missing += 1
            if meta and meta.summary and meta.summary.text:
                cleaned_alt = latex_to_spoken_plain_text(meta.summary.text)
                if cleaned_alt != meta.summary.text:
                    meta.summary.text = cleaned_alt
        if before_missing:
            enrich_document_figures(doc, mode="context", figures_dir=figures_dir, overwrite=False)
            fixes.append(f"Generated/cleaned accessible alt & long description for {before_missing} figure(s).")

    return {
        "fixes_applied": fixes,
        "count": len(fixes),
    }
