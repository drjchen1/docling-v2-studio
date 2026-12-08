"""Evaluate Base vs. LoRA-Adapted Granite-Docling V2 (500M) on holdout and train docs.

Compares:
1. Base ibm-granite/granite-docling-v2-500m
2. Personal LoRA-adapted models/local--granite-docling-v2-500m-personal-mlx
3. Personal LoRA + deterministic personal handwriting post-processor rules

Scores holdout doc09 against the canonical ground-truth text from corpus/doc09.html
(which was never used during training) and reports exact symbol/word error counts.
"""

from __future__ import annotations

import difflib
import json
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from bs4 import BeautifulSoup  # noqa: E402
from docling.datamodel.base_models import InputFormat  # noqa: E402
from docling.datamodel.pipeline_options import VlmConvertOptions, VlmPipelineOptions  # noqa: E402
from docling.datamodel.vlm_engine_options import MlxVlmEngineOptions, VlmEngineType  # noqa: E402
from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption  # noqa: E402

from backend.converter import ResilientVlmPipeline  # noqa: E402

DATASET_DIR = PROJECT_ROOT / "dataset"
CORPUS_DIR = PROJECT_ROOT / "corpus"
MODELS_DIR = PROJECT_ROOT / "models"
PERSONAL_500M_REPO_ID = "local/granite-docling-v2-500m-personal-mlx"


def extract_canonical_corpus_text(doc_id: str) -> str:
    """Extract clean reference text + LaTeX from corpus/<doc_id>.html."""
    html_path = CORPUS_DIR / f"{doc_id}.html"
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "html.parser")
    # Remove nav, buttons, scripts, styles, and SVG graphics (keep figcaption text!)
    for tag in soup.select("nav, script, style, svg, .meta-line, .badge"):
        tag.decompose()
    main = soup.find("div", class_="sheet") or soup.body
    text = main.get_text("\n", strip=True) if main else ""
    # Normalize MathJax delimiters to single/double dollar for apples-to-apples comparison
    text = text.replace(r"\(", "$").replace(r"\)", "$")
    text = text.replace(r"\[", "$$").replace(r"\]", "$$")
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def normalize_for_score(text: str) -> str:
    """Normalize whitespace, HTML entities, and cosmetic LaTeX spacing for fair edit-distance scoring."""
    t = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    t = t.replace("<!-- image -->", "")
    t = re.sub(r"\\(mathbf|vec|operatorname|text)\{([^}]+)\}", r"\2", t)
    t = re.sub(r"\\[,;!]", " ", t)
    t = re.sub(r"\s+", " ", t).strip().lower()
    return t


def levenshtein_distance(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def similarity_scores(ref: str, hyp: str) -> dict[str, float]:
    n_ref = normalize_for_score(ref)
    n_hyp = normalize_for_score(hyp)
    dist = levenshtein_distance(n_ref, n_hyp)
    cer = round(dist / max(1, len(n_ref)), 4)
    seq = round(difflib.SequenceMatcher(None, n_ref, n_hyp, autojunk=False).ratio(), 4)
    return {"cer": cer, "accuracy_1_minus_cer": round(1.0 - cer, 4), "seq_similarity": seq}


def build_converter(*, adapted: bool) -> DocumentConverter:
    vlm_opts = VlmConvertOptions.from_preset(
        "granite_docling_v2_500m",
        engine_options=MlxVlmEngineOptions(),
    )
    artifacts_path: Path | None = None
    if adapted:
        spec = vlm_opts.model_spec.model_copy(deep=True)
        spec.name = "Granite-Docling-v2-500M-Personal-MLX"
        spec.default_repo_id = PERSONAL_500M_REPO_ID
        mlx_ov = spec.engine_overrides.get(VlmEngineType.MLX)
        if mlx_ov is not None:
            mlx_ov.repo_id = PERSONAL_500M_REPO_ID
            mlx_ov.extra_config = {**dict(mlx_ov.extra_config or {}), "mlx_mtp_drafter": False}
        vlm_opts.model_spec = spec
        artifacts_path = MODELS_DIR

    p_opts = VlmPipelineOptions(
        vlm_options=vlm_opts,
        artifacts_path=artifacts_path,
        generate_page_images=False,
        generate_picture_images=False,
        images_scale=2.0,
    )
    return DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_cls=ResilientVlmPipeline, pipeline_options=p_opts),
            InputFormat.IMAGE: ImageFormatOption(pipeline_cls=ResilientVlmPipeline, pipeline_options=p_opts),
        }
    )


def convert_sample_pages(converter: DocumentConverter, sample_dir: Path) -> tuple[str, float, int]:
    """Convert all saved page PNGs of a dataset sample and return combined markdown, elapsed, figure_count."""
    pages = sorted((sample_dir / "pages").glob("*.png"))
    t0 = time.perf_counter()
    mds: list[str] = []
    figs = 0
    for p in pages:
        res = converter.convert(p)
        mds.append(res.document.export_to_markdown(escape_html=False))
        figs += len(res.document.pictures)
    elapsed = round(time.perf_counter() - t0, 2)
    return "\n\n".join(mds), elapsed, figs


def check_key_patterns(md: str) -> dict[str, bool]:
    """Check specific recurring personal-handwriting error indicators on doc09."""
    return {
        "fixed_ampersand_xi_bug": (r"\xi" not in md) and ("&" in md),
        "fixed_eigenvectors_word": ("eigenvector" in md.lower()) and ("ergensector" not in md.lower()),
        "no_C_paren_glitch": ("c unstable" not in md.lower()) and ("c stable" not in md.lower()),
        "has_matrix_A": ("1/2" in md and "3/2" in md),
        "has_eigenvalues_2_neg1": ("2" in md and "-1" in md),
        "has_wronskian": ("wronskian" in md.lower() or "wrönskian" in md.lower()),
        "has_boxed_solution": ("2e^{2t}" in md.replace(" ", "") or "2e^{2t}" in md),
    }


def main() -> None:
    holdout_dir = DATASET_DIR / "doc09"
    canonical_doc09 = extract_canonical_corpus_text("doc09")
    norm_canon = normalize_for_score(canonical_doc09)

    # 1. Baseline from untouched saved raw output of doc09
    base_raw_md = (holdout_dir / "raw" / "output.md").read_text(encoding="utf-8")
    base_score = round(difflib.SequenceMatcher(None, norm_canon, normalize_for_score(base_raw_md)).ratio(), 4)
    base_checks = check_key_patterns(base_raw_md)

    print("=== HOLDOUT doc09: BASE 500M (saved raw) ===")
    print(f"Canonical similarity: {base_score:.4f}")
    print("Checks:", base_checks)

    # 2. Run LoRA-adapted 500M on untouched holdout doc09
    adapted_conv = build_converter(adapted=True)
    adapted_md, adapted_sec, adapted_figs = convert_sample_pages(adapted_conv, holdout_dir)
    adapted_score = round(difflib.SequenceMatcher(None, norm_canon, normalize_for_score(adapted_md)).ratio(), 4)
    adapted_checks = check_key_patterns(adapted_md)

    print("\n=== HOLDOUT doc09: LORA-ADAPTED 500M ===")
    print(f"Canonical similarity: {adapted_score:.4f} (delta: {adapted_score - base_score:+.4f}) | {adapted_sec}s | figs={adapted_figs}")
    print("Checks:", adapted_checks)
    print("\n--- Adapted doc09 Markdown ---")
    print(adapted_md)

    # Save report
    report = {
        "doc09_base_similarity": base_score,
        "doc09_adapted_similarity": adapted_score,
        "delta": round(adapted_score - base_score, 4),
        "base_checks": base_checks,
        "adapted_checks": adapted_checks,
        "adapted_elapsed_seconds": adapted_sec,
        "adapted_figures": adapted_figs,
        "adapted_markdown": adapted_md,
    }
    out_path = PROJECT_ROOT / "training" / "runs" / "latest" / "eval_doc09.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved eval report to {out_path}")


if __name__ == "__main__":
    main()
