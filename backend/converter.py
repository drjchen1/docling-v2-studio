"""Pure Docling v2 conversion service with Standard & Granite-Docling V2 VLM pipelines."""

from __future__ import annotations

import gc
import importlib.util
import json
import os
import platform
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

# Prefer standard HTTPS over hf_xet CAS before importing docling / huggingface_hub
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

import docling
import pypdfium2 as pdfium
from PIL import Image
from pydantic import BaseModel, Field

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import (
    PdfPipelineOptions,
    VlmConvertOptions,
    VlmPipelineOptions,
)
from docling.datamodel.vlm_engine_options import (
    AutoInlineVlmEngineOptions,
    MlxVlmEngineOptions,
    TransformersVlmEngineOptions,
    VlmEngineType,
)
from docling.document_converter import (
    DocumentConverter,
    ImageFormatOption,
    PdfFormatOption,
)
from docling.pipeline.vlm_pipeline import VlmPipeline
from docling_core.types.doc import DoclingDocument
from docling_core.transforms.deserializer.doclang import DocLangDocDeserializer

from backend.accessibility import (
    audit_wcag_compliance,
    auto_remediate_wcag,
    detect_local_vision_models,
    enrich_document_figures,
)
from backend.crop_specialist import (
    crop_refs_from_page,
    detect_suspicious_blocks,
    refine_document_crops,
    transcribe_crop_with_ollama,
)
from backend.exporters import (
    build_accessible_html_body,
    export_doclang_text,
    export_markdown,
    export_native_html,
    export_to_latex,
    extract_figures,
    extract_layout_elements,
    wrap_standalone_accessible_html,
)
from backend.publishers import export_to_epub3, export_to_lms_html

PipelineId = Literal[
    "granite_docling_v2_500m",
    "granite_docling_v2_500m_personal_mlx",
    "granite_docling_v2_2b_mlx_4bit",
    "granite_docling_v2_2b",
    "granite_docling",
    "standard",
]
LOCAL_2B_4BIT_REPO_ID = "local/granite-docling-v2-2b-mlx-4bit"
LOCAL_2B_4BIT_DIRNAME = LOCAL_2B_4BIT_REPO_ID.replace("/", "--")
LOCAL_500M_PERSONAL_REPO_ID = "local/granite-docling-v2-500m-personal-mlx"
LOCAL_500M_PERSONAL_DIRNAME = LOCAL_500M_PERSONAL_REPO_ID.replace("/", "--")
VlmEngineChoice = Literal["auto", "mlx", "transformers"]

SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".tif",
    ".tiff",
    ".bmp",
    ".docx",
    ".pptx",
    ".xlsx",
    ".html",
    ".htm",
    ".md",
    ".asciidoc",
    ".adoc",
}

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}

# Complete DocLang v0.10 tag vocabulary (from doclang.tokenization)
_DOCLANG_TAGS = {
    "doclang", "page_break", "text", "heading", "footnote", "page_header",
    "page_footer", "field_region", "list", "table", "index", "formula",
    "code", "label", "picture", "marker", "group", "field_heading",
    "field_item", "key", "value", "hint", "caption", "description", "summary",
    "thread", "xref", "href", "custom", "layer", "src", "tabular", "checkbox",
    "content", "bold", "italic", "underline", "strikethrough", "superscript",
    "subscript", "handwriting", "rtl", "fcel", "ecel", "ched", "rhed", "corn",
    "srow", "lcel", "ucel", "xcel", "nl", "ldiv", "track", "bdiv", "cover",
    "frame", "audio", "voice", "chapter", "hours", "minutes", "seconds",
    "msecs", "location",
}

_DOCLANG_TOKEN_RE = re.compile(
    r"(<!\[CDATA\[[\s\S]*?\]\]>)"
    r"|(</?(?:" + "|".join(sorted(_DOCLANG_TAGS)) + r")(?:\s+[a-zA-Z0-9_:-]+=\"[^\"]*\")*\s*/?>)"
)
_BARE_AMP_RE = re.compile(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)")


def sanitize_doclang_xml(raw_text: str) -> str | None:
    """Repair unescaped XML chars (&, <, >) and unclosed tags in model-emitted DocLang."""
    if not raw_text:
        return None
    start = raw_text.find("<doclang")
    if start < 0:
        return None
    end = raw_text.find("</doclang>", start)
    fragment = raw_text[start : end + len("</doclang>")] if end >= 0 else raw_text[start:]

    parts: list[str] = []
    open_stack: list[str] = []
    pos = 0

    def _escape_chunk(chunk: str) -> str:
        out = _BARE_AMP_RE.sub("&amp;", chunk)
        out = out.replace("<", "&lt;").replace(">", "&gt;")
        return out

    for m in _DOCLANG_TOKEN_RE.finditer(fragment):
        if m.start() > pos:
            parts.append(_escape_chunk(fragment[pos : m.start()]))
        cdata, tag = m.group(1), m.group(2)
        if cdata is not None:
            parts.append(cdata)
        elif tag is not None:
            parts.append(tag)
            if not tag.endswith("/>"):
                tag_name = re.match(r"</?([a-zA-Z0-9_:-]+)", tag)
                if tag_name:
                    name = tag_name.group(1)
                    if tag.startswith("</"):
                        if name in open_stack:
                            while open_stack and open_stack[-1] != name:
                                open_stack.pop()
                            if open_stack:
                                open_stack.pop()
                    else:
                        open_stack.append(name)
        pos = m.end()

    if pos < len(fragment):
        parts.append(_escape_chunk(fragment[pos:]))

    # Close any unclosed tags (e.g. if generation stopped before </doclang>)
    while open_stack:
        parts.append(f"</{open_stack.pop()}>")

    repaired = "".join(parts)
    if not repaired.rstrip().endswith("</doclang>"):
        repaired += "</doclang>"
    return repaired


class LocalVlmPipelineOptions(VlmPipelineOptions):
    """VlmPipelineOptions that scopes a local model directory strictly to the VLM stage,
    leaving auxiliary enrichment stages (e.g. DocumentPictureClassifier) free to use the HF cache."""

    vlm_artifacts_path: Path | None = None


class ResilientVlmPipeline(VlmPipeline):
    """VlmPipeline subclass that scopes vlm_artifacts_path to VlmConvertModel and repairs
    unescaped LaTeX (&, <, >) in DocLang XML instead of silently dropping pages."""

    def _initialize_new_runtime_system(self, pipeline_options: VlmPipelineOptions) -> None:
        local_vlm_dir = getattr(pipeline_options, "vlm_artifacts_path", None)
        if local_vlm_dir is None:
            super()._initialize_new_runtime_system(pipeline_options)
            return
        saved = self.artifacts_path
        self.artifacts_path = Path(local_vlm_dir).expanduser()
        try:
            super()._initialize_new_runtime_system(pipeline_options)
        finally:
            self.artifacts_path = saved

    def _doclang_page_document(self, conv_res: Any, page: Any, predicted_text: str) -> DoclingDocument:
        fragment = self._extract_doclang_fragment(predicted_text)
        if fragment is not None:
            try:
                document = DocLangDocDeserializer().deserialize_str(fragment)
                self._scale_doclang_to_page(document, page)
                return document
            except Exception:
                pass

        repaired = sanitize_doclang_xml(predicted_text)
        if repaired is not None:
            try:
                document = DocLangDocDeserializer().deserialize_str(repaired)
                self._scale_doclang_to_page(document, page)
                return document
            except Exception:
                pass

        # Fall back to upstream error reporting if repair also failed
        return super()._doclang_page_document(conv_res, page, predicted_text)


class ConversionConfig(BaseModel):
    pipeline: PipelineId = "granite_docling_v2_500m"
    vlm_engine: VlmEngineChoice = "auto"
    do_ocr: bool = True
    do_formula_enrichment: bool = True
    do_table_structure: bool = True
    do_code_enrichment: bool = False
    do_picture_classification: bool = False
    do_picture_description: bool = False
    figure_enrichment_mode: Literal["context", "vlm", "off"] = "context"
    figure_vlm_model: str = "auto"
    auto_fix_wcag: bool = True
    hybrid_crop_ocr: bool = False
    crop_vlm_model: str = "auto"
    images_scale: float = Field(default=2.0, ge=1.0, le=3.0)
    page_range: str | None = None

    def cache_key(self) -> tuple[Any, ...]:
        if self.pipeline == "standard":
            return (
                "standard",
                self.do_ocr,
                self.do_formula_enrichment,
                self.do_table_structure,
                self.do_code_enrichment,
                self.do_picture_classification,
                self.do_picture_description,
                round(self.images_scale, 2),
            )
        return (
            self.pipeline,
            self.vlm_engine,
            self.do_picture_classification,
            self.do_picture_description,
            round(self.images_scale, 2),
        )


def parse_page_range(spec: str | None) -> tuple[int, int] | None:
    """Parse a 1-based page range string such as '1-3' or '2'."""
    if not spec or not spec.strip():
        return None
    cleaned = spec.strip()
    m_single = re.fullmatch(r"(\d+)", cleaned)
    if m_single:
        p = int(m_single.group(1))
        if p < 1:
            raise ValueError("Page numbers must be >= 1.")
        return (p, p)
    m_range = re.fullmatch(r"(\d+)\s*-\s*(\d+)", cleaned)
    if m_range:
        start, end = int(m_range.group(1)), int(m_range.group(2))
        if start < 1 or end < start:
            raise ValueError("Invalid page range. Use e.g. '1-3' where end >= start >= 1.")
        return (start, end)
    raise ValueError("Page range must be a single page (e.g. '1') or range (e.g. '1-3').")


def detect_hardware() -> dict[str, Any]:
    """Detect Apple Silicon, total system RAM, and MLX availability."""
    arch = platform.machine().lower()
    is_macos = platform.system() == "Darwin"
    is_apple_silicon = is_macos and arch in ("arm64", "aarch64")
    has_mlx = importlib.util.find_spec("mlx_vlm") is not None and is_apple_silicon

    ram_gb: float | None = None
    try:
        if is_macos:
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip()
            ram_gb = round(int(out) / (1024**3), 1)
        elif hasattr(os, "sysconf"):
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            ram_gb = round((pages * page_size) / (1024**3), 1)
    except Exception:
        ram_gb = None

    return {
        "os": platform.system(),
        "arch": arch,
        "is_apple_silicon": is_apple_silicon,
        "has_mlx": has_mlx,
        "ram_gb": ram_gb,
        "python_version": platform.python_version(),
        "docling_version": getattr(docling, "__version__", "2.x"),
    }


def has_local_2b_4bit(models_dir: Path | None) -> bool:
    if models_dir is None:
        return False
    return (models_dir / LOCAL_2B_4BIT_DIRNAME / "config.json").is_file()


def has_local_500m_personal(models_dir: Path | None) -> bool:
    if models_dir is None:
        return False
    return (models_dir / LOCAL_500M_PERSONAL_DIRNAME / "config.json").is_file()


def list_pipelines(
    hw: dict[str, Any],
    models_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Return structured catalog of Docling v2 pipelines tailored to local hardware."""
    mlx_note = "Apple Silicon MLX accelerated" if hw["has_mlx"] else "Transformers backend"
    low_ram = hw.get("ram_gb") is not None and hw["ram_gb"] <= 10.0

    pipelines: list[dict[str, Any]] = [
        {
            "id": "granite_docling_v2_500m",
            "name": "Granite-Docling V2 (500M)",
            "badge": "Recommended · Fast" if low_ram else "VLM · Fast",
            "kind": "vlm",
            "model_id": "ibm-granite/granite-docling-v2-500m",
            "output_format": "DocLang",
            "description": (
                f"Single-pass Vision-Language Model (494M params, {mlx_note}). "
                "Reads layout, formulas, tables, and prose into DocLang with low memory usage."
            ),
            "ram_hint": "~1.5 GB RAM",
        },
    ]

    if hw["has_mlx"] and has_local_500m_personal(models_dir):
        pipelines.append(
            {
                "id": "granite_docling_v2_500m_personal_mlx",
                "name": "Granite-Docling V2 (500M · Personal LoRA)",
                "badge": "Fine-Tuned · Your Handwriting",
                "kind": "vlm",
                "model_id": LOCAL_500M_PERSONAL_REPO_ID,
                "output_format": "DocLang",
                "description": (
                    "Your locally LoRA-adapted Granite-Docling V2 (500M) MLX build "
                    "trained on your saved ground-truth handwriting corpus."
                ),
                "ram_hint": "~1.5 GB RAM",
            }
        )

    if hw["has_mlx"] and has_local_2b_4bit(models_dir):
        pipelines.append(
            {
                "id": "granite_docling_v2_2b_mlx_4bit",
                "name": "Granite-Docling V2 (2B · 4-bit MLX)",
                "badge": "Recommended · High Accuracy",
                "kind": "vlm",
                "model_id": LOCAL_2B_4BIT_REPO_ID,
                "output_format": "DocLang",
                "description": (
                    "Locally quantized 4-bit Apple Silicon MLX build of Granite-Docling V2 2B "
                    "(1.8 GB on disk vs 5.0 GB bf16, keeping full-precision vision encoder). "
                    "Runs smoothly on 8 GB Macs without swapping."
                ),
                "ram_hint": "~2.2 GB RAM",
            }
        )

    pipelines.extend(
        [
            {
                "id": "granite_docling_v2_2b",
                "name": "Granite-Docling V2 (2B · Full BF16)",
                "badge": "Unquantized · Heavy on 8 GB" if low_ram else "Recommended · Best Quality",
                "kind": "vlm",
                "model_id": "ibm-granite/granite-docling-v2-2b",
                "output_format": "DocLang",
                "description": (
                    f"Full unquantized Granite-Docling V2 2B model (5.0 GB bf16, {mlx_note}). "
                    "Best accuracy on dense pages, complex tables, and mathematical equations."
                    + (" Heavy on 8 GB Macs (uses swap); prefer the 4-bit MLX or 500M option." if low_ram else "")
                ),
                "ram_hint": "~5.0–6.0 GB RAM",
            },
            {
                "id": "standard",
                "name": "Docling Standard Pipeline (Layout + OCR + Formula)",
                "badge": "Multi-Stage · Configurable",
                "kind": "standard",
                "model_id": "Docling Layout + RapidOCR + CodeFormula",
                "output_format": "DoclingDocument",
                "description": (
                    "Modular Docling v2 pipeline combining layout analysis, RapidOCR, "
                    "TableFormer table structure, and LaTeX formula enrichment."
                ),
                "ram_hint": "~1.5–2.5 GB RAM",
            },
            {
                "id": "granite_docling",
                "name": "Granite-Docling v1 (258M)",
                "badge": "Baseline · Ultra-Light",
                "kind": "vlm",
                "model_id": "ibm-granite/granite-docling-258M",
                "output_format": "DocTags",
                "description": (
                    f"Compact 258M DocTags VLM ({mlx_note}) — useful for A/B benchmarking against Granite-Docling V2."
                ),
                "ram_hint": "~0.9 GB RAM",
            },
        ]
    )
    return pipelines


class DoclingStudioService:
    """Thread-safe Docling v2 conversion & job storage service."""

    def __init__(self, data_dir: Path, models_dir: Path | None = None) -> None:
        self.data_dir = data_dir
        self.models_dir = models_dir if models_dir is not None else (data_dir.parent / "models")
        self.jobs_dir = data_dir / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.hardware = detect_hardware()

        self._lock = threading.Lock()
        self._cached_key: tuple[Any, ...] | None = None
        self._cached_converter: DocumentConverter | None = None

    def _clear_accelerator_memory(self) -> None:
        gc.collect()
        try:
            import mlx.core as mx  # type: ignore[import-not-found]

            if hasattr(mx, "clear_cache"):
                mx.clear_cache()
            elif hasattr(mx, "metal") and hasattr(mx.metal, "clear_cache"):
                mx.metal.clear_cache()
        except Exception:
            pass
        try:
            import torch

            if hasattr(torch, "mps") and torch.backends.mps.is_available():
                torch.mps.empty_cache()
        except Exception:
            pass

    def unload_models(self) -> dict[str, Any]:
        """Release any cached Docling converter & clear MLX/MPS memory caches."""
        with self._lock:
            had_model = self._cached_converter is not None
            prev_key = str(self._cached_key[0]) if self._cached_key else None
            self._cached_converter = None
            self._cached_key = None
            self._clear_accelerator_memory()
            return {"unloaded": had_model, "previous_pipeline": prev_key}

    def _build_converter(self, config: ConversionConfig) -> tuple[DocumentConverter, str]:
        """Instantiate a fresh DocumentConverter for the given config."""
        if config.pipeline == "standard":
            pdf_opts = PdfPipelineOptions(
                do_ocr=config.do_ocr,
                do_formula_enrichment=config.do_formula_enrichment,
                do_table_structure=config.do_table_structure,
                do_code_enrichment=config.do_code_enrichment,
                do_picture_classification=config.do_picture_classification,
                do_picture_description=config.do_picture_description,
                generate_page_images=True,
                generate_picture_images=True,
                images_scale=config.images_scale,
            )
            converter = DocumentConverter(
                format_options={
                    InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_opts),
                    InputFormat.IMAGE: ImageFormatOption(pipeline_options=pdf_opts),
                }
            )
            return converter, "standard"

        # Local LoRA-adapted Granite-Docling V2 (500M Personal MLX)
        if config.pipeline == "granite_docling_v2_500m_personal_mlx":
            if not self.hardware["has_mlx"]:
                raise RuntimeError("Personal LoRA 500M pipeline requires Apple Silicon with mlx-vlm installed.")
            if not has_local_500m_personal(self.models_dir):
                raise RuntimeError(
                    f"Personal LoRA model not found at {self.models_dir / LOCAL_500M_PERSONAL_DIRNAME}."
                )
            vlm_opts = VlmConvertOptions.from_preset(
                "granite_docling_v2_500m",
                engine_options=MlxVlmEngineOptions(),
            )
            spec = vlm_opts.model_spec.model_copy(deep=True)
            spec.name = "Granite-Docling-v2-500M-Personal-MLX"
            spec.default_repo_id = LOCAL_500M_PERSONAL_REPO_ID
            mlx_override = spec.engine_overrides.get(VlmEngineType.MLX)
            if mlx_override is not None:
                mlx_override.repo_id = LOCAL_500M_PERSONAL_REPO_ID
                mlx_override.extra_config = {
                    **dict(mlx_override.extra_config or {}),
                    "mlx_mtp_drafter": False,
                }
            vlm_opts.model_spec = spec

            vlm_pipeline_opts = LocalVlmPipelineOptions(
                vlm_options=vlm_opts,
                vlm_artifacts_path=self.models_dir,
                generate_page_images=True,
                generate_picture_images=True,
                do_picture_classification=config.do_picture_classification,
                do_picture_description=config.do_picture_description,
                images_scale=config.images_scale,
            )
            converter = DocumentConverter(
                format_options={
                    InputFormat.PDF: PdfFormatOption(
                        pipeline_cls=ResilientVlmPipeline,
                        pipeline_options=vlm_pipeline_opts,
                    ),
                    InputFormat.IMAGE: ImageFormatOption(
                        pipeline_cls=ResilientVlmPipeline,
                        pipeline_options=vlm_pipeline_opts,
                    ),
                }
            )
            return converter, "mlx-personal-lora"

        # Local 4-bit MLX quantized Granite-Docling V2 (2B)
        if config.pipeline == "granite_docling_v2_2b_mlx_4bit":
            if not self.hardware["has_mlx"]:
                raise RuntimeError("4-bit MLX 2B pipeline requires Apple Silicon with mlx-vlm installed.")
            if not has_local_2b_4bit(self.models_dir):
                raise RuntimeError(
                    f"Local 4-bit MLX model not found at {self.models_dir / LOCAL_2B_4BIT_DIRNAME}."
                )
            vlm_opts = VlmConvertOptions.from_preset(
                "granite_docling_v2_2b",
                engine_options=MlxVlmEngineOptions(),
            )
            spec = vlm_opts.model_spec.model_copy(deep=True)
            spec.name = "Granite-Docling-v2-2B-MLX-4bit"
            spec.default_repo_id = LOCAL_2B_4BIT_REPO_ID
            mlx_override = spec.engine_overrides.get(VlmEngineType.MLX)
            if mlx_override is not None:
                mlx_override.repo_id = LOCAL_2B_4BIT_REPO_ID
                mlx_override.extra_config = {
                    **dict(mlx_override.extra_config or {}),
                    "mlx_mtp_drafter": False,
                }
            vlm_opts.model_spec = spec

            vlm_pipeline_opts = LocalVlmPipelineOptions(
                vlm_options=vlm_opts,
                vlm_artifacts_path=self.models_dir,
                generate_page_images=True,
                generate_picture_images=True,
                do_picture_classification=config.do_picture_classification,
                do_picture_description=config.do_picture_description,
                images_scale=config.images_scale,
            )
            converter = DocumentConverter(
                format_options={
                    InputFormat.PDF: PdfFormatOption(
                        pipeline_cls=ResilientVlmPipeline,
                        pipeline_options=vlm_pipeline_opts,
                    ),
                    InputFormat.IMAGE: ImageFormatOption(
                        pipeline_cls=ResilientVlmPipeline,
                        pipeline_options=vlm_pipeline_opts,
                    ),
                }
            )
            return converter, "mlx-4bit"

        # VLM Pipeline (Granite-Docling V2 500M / 2B or Granite-Docling 258M)
        resolved_engine = config.vlm_engine
        if resolved_engine == "auto":
            if self.hardware["has_mlx"]:
                engine_opts = MlxVlmEngineOptions()
                resolved_engine = "mlx"
            else:
                engine_opts = AutoInlineVlmEngineOptions()
                resolved_engine = "auto_inline"
        elif resolved_engine == "mlx":
            if not self.hardware["has_mlx"]:
                raise RuntimeError("MLX engine requested, but mlx-vlm is not available on this machine.")
            engine_opts = MlxVlmEngineOptions()
        else:
            engine_opts = TransformersVlmEngineOptions()

        vlm_opts = VlmConvertOptions.from_preset(
            config.pipeline,
            engine_options=engine_opts,
        )
        vlm_pipeline_opts = VlmPipelineOptions(
            vlm_options=vlm_opts,
            generate_page_images=True,
            generate_picture_images=True,
            do_picture_classification=config.do_picture_classification,
            do_picture_description=config.do_picture_description,
            images_scale=config.images_scale,
        )
        converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(
                    pipeline_cls=ResilientVlmPipeline,
                    pipeline_options=vlm_pipeline_opts,
                ),
                InputFormat.IMAGE: ImageFormatOption(
                    pipeline_cls=ResilientVlmPipeline,
                    pipeline_options=vlm_pipeline_opts,
                ),
            }
        )
        return converter, resolved_engine

    def _get_converter(self, config: ConversionConfig) -> tuple[DocumentConverter, str]:
        key = config.cache_key()
        if self._cached_converter is not None and self._cached_key == key:
            if config.pipeline == "standard":
                engine_label = "standard"
            elif config.pipeline == "granite_docling_v2_500m_personal_mlx":
                engine_label = "mlx-personal-lora"
            elif config.pipeline == "granite_docling_v2_2b_mlx_4bit":
                engine_label = "mlx-4bit"
            elif config.vlm_engine == "mlx" or (config.vlm_engine == "auto" and self.hardware["has_mlx"]):
                engine_label = "mlx"
            else:
                engine_label = config.vlm_engine
            return self._cached_converter, engine_label

        # Free previous pipeline before loading a new one (important on 8 GB Macs)
        if self._cached_converter is not None:
            self._cached_converter = None
            self._cached_key = None
            self._clear_accelerator_memory()

        converter, engine_label = self._build_converter(config)
        self._cached_converter = converter
        self._cached_key = key
        return converter, engine_label

    def _render_original_pages(
        self,
        source_path: Path,
        doc: Any,
        pages_dir: Path,
        job_id: str,
        page_range: tuple[int, int] | None,
    ) -> list[dict[str, Any]]:
        """Produce crisp PNG previews for each converted page."""
        pages_dir.mkdir(parents=True, exist_ok=True)
        rendered: list[dict[str, Any]] = []

        # 1. Prefer Docling's generated page images if present
        doc_page_nos = sorted(int(p) for p in doc.pages.keys())
        for pno in doc_page_nos:
            page_obj = doc.pages[pno]
            pil_img = getattr(getattr(page_obj, "image", None), "pil_image", None)
            if pil_img is not None:
                fname = f"page_{pno:03d}.png"
                pil_img.save(pages_dir / fname, format="PNG")
                rendered.append(
                    {
                        "page_no": pno,
                        "url": f"/api/jobs/{job_id}/pages/{fname}",
                        "width": pil_img.width,
                        "height": pil_img.height,
                    }
                )

        if rendered:
            return rendered

        # 2. Fallback: render directly from PDF via pypdfium2 or load source image via Pillow
        ext = source_path.suffix.lower()
        if ext == ".pdf":
            pdf = pdfium.PdfDocument(str(source_path))
            total = len(pdf)
            start = page_range[0] if page_range else 1
            end = min(total, page_range[1]) if page_range else total
            for pno in range(start, end + 1):
                page = pdf[pno - 1]
                pil_img = page.render(scale=2.0).to_pil()
                fname = f"page_{pno:03d}.png"
                pil_img.save(pages_dir / fname, format="PNG")
                rendered.append(
                    {
                        "page_no": pno,
                        "url": f"/api/jobs/{job_id}/pages/{fname}",
                        "width": pil_img.width,
                        "height": pil_img.height,
                    }
                )
            pdf.close()
        elif ext in IMAGE_EXTENSIONS:
            with Image.open(source_path) as img:
                rgb = img.convert("RGB")
                fname = "page_001.png"
                rgb.save(pages_dir / fname, format="PNG")
                rendered.append(
                    {
                        "page_no": 1,
                        "url": f"/api/jobs/{job_id}/pages/{fname}",
                        "width": rgb.width,
                        "height": rgb.height,
                    }
                )
        return rendered

    def convert_file(
        self,
        original_filename: str,
        file_bytes: bytes,
        config: ConversionConfig,
    ) -> dict[str, Any]:
        """Run Docling v2 conversion, persist artifacts, and return the full workbench payload."""
        ext = Path(original_filename).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file type '{ext or '(none)'}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
            )

        parsed_range = parse_page_range(config.page_range)
        job_id = f"{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
        job_dir = self.jobs_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)

        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(original_filename).stem).strip("._") or "document"
        source_path = job_dir / f"source{ext}"
        source_path.write_bytes(file_bytes)

        started = time.perf_counter()
        with self._lock:
            converter, resolved_engine = self._get_converter(config)
            convert_kwargs: dict[str, Any] = {}
            if parsed_range is not None and ext == ".pdf":
                convert_kwargs["page_range"] = parsed_range
            conv_result = converter.convert(source_path, **convert_kwargs)
            doc = conv_result.document

        elapsed = round(time.perf_counter() - started, 2)

        # Extract original page images and initial cropped figure PNGs
        pages = self._render_original_pages(
            source_path=source_path,
            doc=doc,
            pages_dir=job_dir / "pages",
            job_id=job_id,
            page_range=parsed_range,
        )
        extract_figures(doc, job_dir / "figures", job_id)

        # Phase 3 Two-Speed Hybrid OCR: refine only flagged bounding-box crops with local VLM
        crop_summary: dict[str, Any] | None = None
        if config.hybrid_crop_ocr:
            ram_gb = self.hardware.get("ram_gb") or 8
            if ram_gb <= 10:
                self.unload_models()
            crop_summary = refine_document_crops(
                doc,
                pages_dir=job_dir / "pages",
                model=config.crop_vlm_model,
            )

        # Phase 1 accessibility passes: heading/table/formula normalization + context-grounded figures
        if config.auto_fix_wcag:
            auto_remediate_wcag(doc, figures_dir=job_dir / "figures")

        if config.figure_enrichment_mode == "vlm" and doc.pictures:
            ram_gb = self.hardware.get("ram_gb") or 8
            if ram_gb <= 10:
                self.unload_models()
            enrich_document_figures(
                doc,
                mode="vlm",
                vlm_model=config.figure_vlm_model,
                figures_dir=job_dir / "figures",
                overwrite=True,
            )
        elif config.figure_enrichment_mode == "context" and doc.pictures:
            enrich_document_figures(
                doc,
                mode="context",
                figures_dir=job_dir / "figures",
                overwrite=False,
            )

        pipeline_title = next(
            (p["name"] for p in list_pipelines(self.hardware, self.models_dir) if p["id"] == config.pipeline),
            config.pipeline,
        )
        warnings_list: list[str] = []
        for err in getattr(conv_result, "errors", None) or []:
            pno = getattr(err, "page_no", None)
            msg = getattr(err, "error_message", str(err))
            prefix = f"Page {pno}: " if pno is not None else ""
            warnings_list.append(f"{prefix}{msg}")

        payload = self._write_job_outputs_and_payload(
            job_id=job_id,
            job_dir=job_dir,
            doc=doc,
            original_filename=original_filename,
            safe_stem=safe_stem,
            created_at=datetime.now(timezone.utc).isoformat(),
            elapsed=elapsed,
            status_str=str(getattr(conv_result.status, "value", conv_result.status)),
            warnings_list=warnings_list,
            pipeline_id=config.pipeline,
            pipeline_title=pipeline_title,
            resolved_engine=resolved_engine,
            config_dict=config.model_dump(),
            pages=pages,
        )
        if crop_summary is not None:
            payload["crop_refinement"] = crop_summary
            (job_dir / "result.json").write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8",
            )
        return payload

    def _write_job_outputs_and_payload(
        self,
        *,
        job_id: str,
        job_dir: Path,
        doc: DoclingDocument,
        original_filename: str,
        safe_stem: str,
        created_at: str,
        elapsed: float,
        status_str: str,
        warnings_list: list[str],
        pipeline_id: str,
        pipeline_title: str,
        resolved_engine: str,
        config_dict: dict[str, Any],
        pages: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Serialize all export formats, figures, layout bboxes, and WCAG 2.2 AA audit to disk."""
        figures, figures_by_ref = extract_figures(doc, job_dir / "figures", job_id)
        layout_elements, element_counts = extract_layout_elements(doc)
        wcag_audit = audit_wcag_compliance(doc)
        flagged_crops = detect_suspicious_blocks(doc)

        accessible_body, per_page_accessible = build_accessible_html_body(
            doc, figures_by_ref, embed_figure_data_uris=False
        )
        standalone_body, _ = build_accessible_html_body(
            doc, figures_by_ref, embed_figure_data_uris=True
        )
        standalone_html = wrap_standalone_accessible_html(
            title=Path(original_filename).stem,
            body_html=standalone_body,
            pipeline_label=f"Docling v2 ({pipeline_title})",
        )
        lms_html = export_to_lms_html(
            doc,
            figures_by_ref,
            title=Path(original_filename).stem,
        )
        epub_bytes = export_to_epub3(
            doc,
            figures_by_ref,
            title=Path(original_filename).stem,
            pipeline_label=f"Docling v2 ({pipeline_title})",
        )
        native_html = export_native_html(doc)
        markdown_full = export_markdown(doc)
        latex_full = export_to_latex(doc, title=Path(original_filename).stem)
        doclang_full = export_doclang_text(doc)
        doc_dict = doc.export_to_dict()

        per_page_markdown: dict[str, str] = {}
        per_page_native_html: dict[str, str] = {}
        page_numbers = [p["page_no"] for p in pages] or sorted(int(k) for k in doc.pages.keys()) or [1]
        for pno in page_numbers:
            try:
                per_page_markdown[str(pno)] = export_markdown(doc, page_no=pno)
            except Exception:
                per_page_markdown[str(pno)] = ""
            try:
                per_page_native_html[str(pno)] = export_native_html(doc, page_no=pno)
            except Exception:
                per_page_native_html[str(pno)] = ""

        exports_dir = job_dir / "exports"
        exports_dir.mkdir(exist_ok=True)
        raw_snapshot = job_dir / "raw_docling.json"
        if not raw_snapshot.is_file():
            raw_snapshot.write_text(
                json.dumps(doc_dict, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        (exports_dir / f"{safe_stem}.html").write_text(standalone_html, encoding="utf-8")
        (exports_dir / f"{safe_stem}.lms.html").write_text(lms_html, encoding="utf-8")
        (exports_dir / f"{safe_stem}.epub").write_bytes(epub_bytes)
        (exports_dir / f"{safe_stem}.native.html").write_text(native_html, encoding="utf-8")
        (exports_dir / f"{safe_stem}.md").write_text(markdown_full, encoding="utf-8")
        (exports_dir / f"{safe_stem}.tex").write_text(latex_full, encoding="utf-8")
        (exports_dir / f"{safe_stem}.doclang.txt").write_text(doclang_full, encoding="utf-8")
        (exports_dir / f"{safe_stem}.json").write_text(
            json.dumps(doc_dict, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        payload: dict[str, Any] = {
            "job_id": job_id,
            "filename": original_filename,
            "safe_stem": safe_stem,
            "created_at": created_at,
            "elapsed_seconds": elapsed,
            "status": status_str,
            "warnings": warnings_list,
            "pipeline": pipeline_id,
            "pipeline_name": pipeline_title,
            "resolved_engine": resolved_engine,
            "config": config_dict,
            "page_count": len(page_numbers),
            "pages": pages,
            "figures": figures,
            "elements": layout_elements,
            "element_counts": element_counts,
            "wcag_audit": wcag_audit,
            "flagged_crops": flagged_crops,
            "outputs": {
                "accessible_html": accessible_body,
                "accessible_html_by_page": {str(k): v for k, v in per_page_accessible.items()},
                "native_html": native_html,
                "native_html_by_page": per_page_native_html,
                "markdown": markdown_full,
                "markdown_by_page": per_page_markdown,
                "latex": latex_full,
                "doclang": doclang_full,
                "json": doc_dict,
            },
        }
        (job_dir / "result.json").write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )
        return payload

    def enrich_job_figures(
        self,
        job_id: str,
        *,
        mode: Literal["context", "vlm"] = "vlm",
        vlm_model: str = "auto",
        target_ref: str | None = None,
    ) -> dict[str, Any] | None:
        """Enrich figures on an existing conversion job without re-running full-page OCR."""
        job = self.get_job(job_id)
        job_dir = self._safe_job_dir(job_id)
        if job is None or job_dir is None:
            return None
        doc = DoclingDocument.model_validate(job["outputs"]["json"])
        if mode == "vlm" and doc.pictures:
            ram_gb = self.hardware.get("ram_gb") or 8
            if ram_gb <= 10:
                self.unload_models()
        summary = enrich_document_figures(
            doc,
            mode=mode,
            vlm_model=vlm_model,
            target_ref=target_ref,
            figures_dir=job_dir / "figures",
            overwrite=True,
        )
        self._clear_editor_session_files(job_dir)
        updated = self._write_job_outputs_and_payload(
            job_id=job_id,
            job_dir=job_dir,
            doc=doc,
            original_filename=job["filename"],
            safe_stem=job["safe_stem"],
            created_at=job["created_at"],
            elapsed=job["elapsed_seconds"],
            status_str=job.get("status", "success"),
            warnings_list=job.get("warnings", []),
            pipeline_id=job["pipeline"],
            pipeline_title=job.get("pipeline_name", job["pipeline"]),
            resolved_engine=job.get("resolved_engine", ""),
            config_dict=job.get("config", {}),
            pages=job.get("pages", []),
        )
        updated["enrichment_summary"] = summary
        return updated

    def remediate_job_wcag(self, job_id: str) -> dict[str, Any] | None:
        """Apply deterministic WCAG 2.2 AA auto-fixes to an existing job and regenerate exports."""
        job = self.get_job(job_id)
        job_dir = self._safe_job_dir(job_id)
        if job is None or job_dir is None:
            return None
        doc = DoclingDocument.model_validate(job["outputs"]["json"])
        remediation = auto_remediate_wcag(doc, figures_dir=job_dir / "figures")
        self._clear_editor_session_files(job_dir)
        updated = self._write_job_outputs_and_payload(
            job_id=job_id,
            job_dir=job_dir,
            doc=doc,
            original_filename=job["filename"],
            safe_stem=job["safe_stem"],
            created_at=job["created_at"],
            elapsed=job["elapsed_seconds"],
            status_str=job.get("status", "success"),
            warnings_list=job.get("warnings", []),
            pipeline_id=job["pipeline"],
            pipeline_title=job.get("pipeline_name", job["pipeline"]),
            resolved_engine=job.get("resolved_engine", ""),
            config_dict=job.get("config", {}),
            pages=job.get("pages", []),
        )
        updated["remediation_summary"] = remediation
        return updated

    def refine_job_crops(
        self,
        job_id: str,
        *,
        model: str = "auto",
        target_refs: list[str] | None = None,
        max_crops: int = 8,
    ) -> dict[str, Any] | None:
        """Run selective crop-level VLM refinement on an existing job and regenerate exports."""
        job = self.get_job(job_id)
        job_dir = self._safe_job_dir(job_id)
        if job is None or job_dir is None:
            return None
        doc = DoclingDocument.model_validate(job["outputs"]["json"])
        ram_gb = self.hardware.get("ram_gb") or 8
        if ram_gb <= 10:
            self.unload_models()
        summary = refine_document_crops(
            doc,
            pages_dir=job_dir / "pages",
            model=model,
            target_refs=target_refs,
            max_crops=max_crops,
        )
        if summary["refined_count"] > 0:
            auto_remediate_wcag(doc, figures_dir=job_dir / "figures")
        self._clear_editor_session_files(job_dir)
        updated = self._write_job_outputs_and_payload(
            job_id=job_id,
            job_dir=job_dir,
            doc=doc,
            original_filename=job["filename"],
            safe_stem=job["safe_stem"],
            created_at=job["created_at"],
            elapsed=job["elapsed_seconds"],
            status_str=job.get("status", "success"),
            warnings_list=job.get("warnings", []),
            pipeline_id=job["pipeline"],
            pipeline_title=job.get("pipeline_name", job["pipeline"]),
            resolved_engine=job.get("resolved_engine", ""),
            config_dict=job.get("config", {}),
            pages=job.get("pages", []),
        )
        updated["crop_refinement"] = summary
        return updated

    def reread_single_crop(
        self,
        job_id: str,
        *,
        refs: list[str],
        label: str = "text",
        model: str = "auto",
    ) -> dict[str, Any] | None:
        """Re-read a single block's union bounding box crop without mutating unsaved editor state."""
        import base64
        from io import BytesIO

        job = self.get_job(job_id)
        job_dir = self._safe_job_dir(job_id)
        if job is None or job_dir is None:
            return None
        base_dict = self._load_block_base_dict(job_dir, job)
        doc = DoclingDocument.model_validate(base_dict)
        cropped = crop_refs_from_page(doc, refs, job_dir / "pages")
        if cropped is None:
            # Fallback to current job doc if block was added/rebuilt
            doc = DoclingDocument.model_validate(job["outputs"]["json"])
            cropped = crop_refs_from_page(doc, refs, job_dir / "pages")
        if cropped is None:
            raise ValueError("No bounding box coordinates available on the page for this block.")
        crop_img, page_no, norm_bbox = cropped
        ram_gb = self.hardware.get("ram_gb") or 8
        if ram_gb <= 10:
            self.unload_models()
        text, used_model = transcribe_crop_with_ollama(
            crop_img,
            label=label,
            model=model,
            unload_after=True,
            raise_on_error=True,
        )
        if text is None:
            raise RuntimeError(
                "Local vision model did not return a transcription. Ensure Ollama is running with a vision model."
            )
        buf = BytesIO()
        crop_img.save(buf, format="PNG")
        crop_uri = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"
        return {
            "text": text,
            "model_used": used_model,
            "page_no": page_no,
            "bbox": norm_bbox,
            "crop_data_uri": crop_uri,
        }

    def _clear_editor_session_files(self, job_dir: Path) -> None:
        for fname in ("edited_blocks.json", "block_base_docling.json"):
            f = job_dir / fname
            if f.is_file():
                f.unlink()

    def _load_block_base_dict(self, job_dir: Path, job: dict[str, Any]) -> dict[str, Any]:
        for fname in ("block_base_docling.json", "raw_docling.json"):
            candidate = job_dir / fname
            if candidate.is_file():
                try:
                    return json.loads(candidate.read_text(encoding="utf-8"))
                except Exception:
                    pass
        return job["outputs"]["json"]

    def get_editor_blocks_payload(self, job_id: str) -> dict[str, Any] | None:
        """Return raw baseline blocks plus any live-synced edited blocks for the Ground Truth Editor."""
        from backend.dataset import extract_editable_blocks

        job = self.get_job(job_id)
        job_dir = self._safe_job_dir(job_id)
        if job is None or job_dir is None:
            return None

        raw_snap = job_dir / "raw_docling.json"
        if not raw_snap.is_file():
            raw_snap.write_text(
                json.dumps(job["outputs"]["json"], indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

        edited_file = job_dir / "edited_blocks.json"
        base_file = job_dir / "block_base_docling.json"
        if edited_file.is_file() and base_file.is_file():
            try:
                base_dict = json.loads(base_file.read_text(encoding="utf-8"))
                raw_blocks = extract_editable_blocks(base_dict)
                edited_blocks = json.loads(edited_file.read_text(encoding="utf-8"))
                return {"job_id": job_id, "blocks": edited_blocks, "raw_blocks": raw_blocks}
            except Exception:
                pass

        current_dict = job["outputs"]["json"]
        base_file.write_text(
            json.dumps(current_dict, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        blocks = extract_editable_blocks(current_dict)
        return {"job_id": job_id, "blocks": blocks, "raw_blocks": blocks}

    def apply_job_blocks(
        self,
        job_id: str,
        blocks: list[Any],
        *,
        reset_to_raw: bool = False,
    ) -> dict[str, Any] | None:
        """Apply Ground Truth Editor block changes directly to the active job's views and exports."""
        from backend.dataset import apply_block_edits

        job = self.get_job(job_id)
        job_dir = self._safe_job_dir(job_id)
        if job is None or job_dir is None:
            return None

        raw_snap = job_dir / "raw_docling.json"
        if not raw_snap.is_file():
            raw_snap.write_text(
                json.dumps(job["outputs"]["json"], indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

        if reset_to_raw:
            raw_dict = json.loads(raw_snap.read_text(encoding="utf-8"))
            doc = DoclingDocument.model_validate(raw_dict)
            self._clear_editor_session_files(job_dir)
            edit_stats: dict[str, Any] = {"reset": True}
        else:
            base_dict = self._load_block_base_dict(job_dir, job)
            doc, edit_stats = apply_block_edits(base_dict, blocks)
            (job_dir / "edited_blocks.json").write_text(
                json.dumps([b.model_dump() for b in blocks], indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

        updated = self._write_job_outputs_and_payload(
            job_id=job_id,
            job_dir=job_dir,
            doc=doc,
            original_filename=job["filename"],
            safe_stem=job["safe_stem"],
            created_at=job["created_at"],
            elapsed=job["elapsed_seconds"],
            status_str=job.get("status", "success"),
            warnings_list=job.get("warnings", []),
            pipeline_id=job["pipeline"],
            pipeline_title=job.get("pipeline_name", job["pipeline"]),
            resolved_engine=job.get("resolved_engine", ""),
            config_dict=job.get("config", {}),
            pages=job.get("pages", []),
        )
        updated["applied_edits"] = edit_stats
        return updated

    def list_jobs(self, limit: int = 30) -> list[dict[str, Any]]:
        """List saved conversion jobs newest-first without loading giant payloads."""
        items: list[dict[str, Any]] = []
        if not self.jobs_dir.exists():
            return items
        for job_dir in sorted(self.jobs_dir.iterdir(), reverse=True):
            result_file = job_dir / "result.json"
            if not result_file.is_file():
                continue
            try:
                data = json.loads(result_file.read_text(encoding="utf-8"))
                items.append(
                    {
                        "job_id": data["job_id"],
                        "filename": data["filename"],
                        "created_at": data["created_at"],
                        "elapsed_seconds": data["elapsed_seconds"],
                        "pipeline": data["pipeline"],
                        "pipeline_name": data.get("pipeline_name", data["pipeline"]),
                        "resolved_engine": data.get("resolved_engine", ""),
                        "page_count": data.get("page_count", 0),
                        "figure_count": len(data.get("figures", [])),
                        "element_counts": data.get("element_counts", {}),
                    }
                )
            except Exception:
                continue
            if len(items) >= limit:
                break
        return items

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        job_dir = self._safe_job_dir(job_id)
        if job_dir is None:
            return None
        result_file = job_dir / "result.json"
        if not result_file.is_file():
            return None
        data = json.loads(result_file.read_text(encoding="utf-8"))
        if data.get("outputs", {}).get("json") and ("wcag_audit" not in data or "flagged_crops" not in data):
            try:
                doc = DoclingDocument.model_validate(data["outputs"]["json"])
                if "wcag_audit" not in data:
                    data["wcag_audit"] = audit_wcag_compliance(doc)
                if "flagged_crops" not in data:
                    data["flagged_crops"] = detect_suspicious_blocks(doc)
            except Exception:
                pass
        return data

    def delete_job(self, job_id: str) -> bool:
        import shutil

        job_dir = self._safe_job_dir(job_id)
        if job_dir is None or not job_dir.exists():
            return False
        shutil.rmtree(job_dir)
        return True

    def get_export_file(self, job_id: str, fmt: str) -> tuple[Path, str] | None:
        job = self.get_job(job_id)
        job_dir = self._safe_job_dir(job_id)
        if job is None or job_dir is None:
            return None
        stem = job["safe_stem"]
        ext_map = {
            "html": (f"{stem}.html", "text/html; charset=utf-8"),
            "epub": (f"{stem}.epub", "application/epub+zip"),
            "lms_html": (f"{stem}.lms.html", "text/html; charset=utf-8"),
            "native_html": (f"{stem}.native.html", "text/html; charset=utf-8"),
            "md": (f"{stem}.md", "text/markdown; charset=utf-8"),
            "tex": (f"{stem}.tex", "application/x-tex; charset=utf-8"),
            "doclang": (f"{stem}.doclang.txt", "text/plain; charset=utf-8"),
            "json": (f"{stem}.json", "application/json; charset=utf-8"),
        }
        if fmt not in ext_map:
            return None
        fname, media_type = ext_map[fmt]
        exports_dir = job_dir / "exports"
        exports_dir.mkdir(exist_ok=True)
        path = exports_dir / fname
        if not path.is_file() and fmt in ("epub", "lms_html") and job.get("outputs", {}).get("json"):
            try:
                doc = DoclingDocument.model_validate(job["outputs"]["json"])
                _, figs_by_ref = extract_figures(doc, job_dir / "figures", job_id)
                doc_title = Path(job.get("filename", stem)).stem
                pipe_lbl = f"Docling v2 ({job.get('pipeline_name', job.get('pipeline', ''))})"
                if fmt == "epub":
                    path.write_bytes(
                        export_to_epub3(doc, figs_by_ref, title=doc_title, pipeline_label=pipe_lbl)
                    )
                elif fmt == "lms_html":
                    path.write_text(
                        export_to_lms_html(doc, figs_by_ref, title=doc_title),
                        encoding="utf-8",
                    )
            except Exception:
                return None
        if not path.is_file():
            return None
        return path, media_type

    def restore_job_from_dataset_sample(
        self,
        sample_dir: Path,
        meta: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Rebuild a live workbench job from a saved dataset/<doc_id>/ directory if the original job was deleted."""
        import shutil

        raw_json_path = sample_dir / "raw" / "docling.json"
        corr_json_path = sample_dir / "corrected" / "docling.json"
        src_json_path = raw_json_path if raw_json_path.is_file() else corr_json_path
        if not src_json_path.is_file():
            return None

        raw_id = str(meta.get("job_id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", raw_id):
            raw_id = f"{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"

        job_dir = self.jobs_dir / raw_id
        pages_dir = job_dir / "pages"
        figs_dir = job_dir / "figures"
        pages_dir.mkdir(parents=True, exist_ok=True)
        figs_dir.mkdir(parents=True, exist_ok=True)

        rendered_pages: list[dict[str, Any]] = []
        src_pages = sample_dir / "pages"
        if src_pages.is_dir():
            for idx, png in enumerate(sorted(src_pages.glob("*.png")), start=1):
                shutil.copy2(png, pages_dir / png.name)
                m_pno = re.search(r"(\d+)", png.stem)
                pno = int(m_pno.group(1)) if m_pno else idx
                w, h = 0, 0
                try:
                    with Image.open(png) as im:
                        w, h = im.size
                except Exception:
                    pass
                rendered_pages.append(
                    {
                        "page_no": pno,
                        "url": f"/api/jobs/{raw_id}/pages/{png.name}",
                        "width": w,
                        "height": h,
                    }
                )

        src_figs = sample_dir / "figures"
        if src_figs.is_dir():
            for png in sorted(src_figs.glob("*.png")):
                shutil.copy2(png, figs_dir / png.name)

        doc_dict = json.loads(src_json_path.read_text(encoding="utf-8"))
        doc = DoclingDocument.model_validate(doc_dict)
        orig_filename = str(meta.get("source_filename") or f"{meta.get('doc_id', 'sample')}.pdf")
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(orig_filename).stem).strip("._") or "document"
        pipe_id = str(meta.get("pipeline") or "granite_docling_v2_500m")
        pipe_name = str(meta.get("pipeline_name") or pipe_id)

        return self._write_job_outputs_and_payload(
            job_id=raw_id,
            job_dir=job_dir,
            doc=doc,
            original_filename=orig_filename,
            safe_stem=safe_stem,
            created_at=str(meta.get("updated_at") or datetime.now(timezone.utc).isoformat()),
            elapsed=0.0,
            status_str="restored",
            warnings_list=[],
            pipeline_id=pipe_id,
            pipeline_title=pipe_name,
            resolved_engine=str(meta.get("resolved_engine") or "dataset"),
            config_dict={},
            pages=rendered_pages,
        )

    def _safe_job_dir(self, job_id: str) -> Path | None:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", job_id):
            return None
        candidate = (self.jobs_dir / job_id).resolve()
        root = self.jobs_dir.resolve()
        if candidate == root or not candidate.is_relative_to(root):
            return None
        return candidate
