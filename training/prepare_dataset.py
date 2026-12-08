"""Prepare native Granite-Docling V2 DocLang JSONL dataset for MLX LoRA fine-tuning.

Reads all split=='train' samples from dataset/<doc_id>/, converts corrected DocLang
back into Granite-Docling V2's exact compact native token format (splitting multi-page
documents per page, turning inline $...$ into <formula>...</formula>, stripping CDATA
and pretty-printing whitespace), and generates photometric augmentations that keep
<location> coordinates 100% pixel-accurate.
"""

from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageEnhance, ImageFilter

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = PROJECT_ROOT / "dataset"
RUN_DIR = PROJECT_ROOT / "training" / "runs" / "latest"

_CDATA_RE = re.compile(r"<!\[CDATA\[([\s\S]*?)\]\]>")
_DOUBLE_DOLLAR_RE = re.compile(r"(?<!\\)\$\$([^$<>\n]+?)(?<!\\)\$\$")
_INLINE_DOLLAR_RE = re.compile(r"(?<!\\)\$([^$<>\n]+?)(?<!\\)\$")
_BETWEEN_TAGS_WS_RE = re.compile(r">\s+<")
_TAG_LEAD_WS_RE = re.compile(r"(<(?:text|heading(?:\s+[^>]*)?|formula|caption|footnote|list(?:\s+[^>]*)?|fcel|ched|rhed)>)\s+")
_TAG_TRAIL_WS_RE = re.compile(r"\s+(</(?:text|heading|formula|caption|footnote|list)>|<(?:fcel|ecel|ched|rhed|nl)/>)")


def _convert_inline_dollars_to_formula(doclang_body: str) -> str:
    """Convert inline $...$ and $$...$$ inside text/heading/table content into native <formula>...</formula>."""
    # Only replace outside existing <formula>...</formula> blocks, and never cross XML tags (< or >)
    parts = re.split(r"(<formula>[\s\S]*?</formula>)", doclang_body)
    out: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            out.append(part)
        else:
            step1 = _DOUBLE_DOLLAR_RE.sub(lambda m: f"<formula>{m.group(1).strip()}</formula>", part)
            step2 = _INLINE_DOLLAR_RE.sub(lambda m: f"<formula>{m.group(1).strip()}</formula>", step1)
            out.append(step2)
    return "".join(out)


def to_native_doclang_pages(pretty_doclang: str) -> list[str]:
    """Convert pretty-printed multi-page Docling DocLang into per-page compact native DocLang."""
    text = pretty_doclang.strip()
    # Unwrap outer <doclang ...> ... </doclang>
    text = re.sub(r"^<doclang[^>]*>", "", text)
    text = re.sub(r"</doclang>\s*$", "", text)

    # Split pages on <page_break/>
    raw_pages = re.split(r"<page_break\s*/>", text)
    native_pages: list[str] = []

    for page_chunk in raw_pages:
        chunk = page_chunk.strip()
        if not chunk:
            continue
        # Unwrap CDATA sections (model emits raw text, not XML CDATA wrappers)
        chunk = _CDATA_RE.sub(lambda m: m.group(1), chunk)
        # Unescape XML entities inside text so model trains on natural characters
        chunk = html.unescape(chunk)
        # Collapse indentation/newlines between XML tags
        chunk = re.sub(r"\r?\n\s*", "", chunk)
        # Collapse stray spaces right inside opening/closing tags
        chunk = _BETWEEN_TAGS_WS_RE.sub("><", chunk)
        chunk = _TAG_LEAD_WS_RE.sub(r"\1", chunk)
        chunk = _TAG_TRAIL_WS_RE.sub(r"\1", chunk)
        # Restore space after <location .../> only if needed? No — Granite-Docling V2 emits
        # <location value="46"/><location value="96"/>Suppose ... with NO space after />!
        chunk = re.sub(r'(<location\s+value="\d+"\s*/>)\s+', r"\1", chunk)
        # Convert inline $...$ to native <formula>...</formula>
        chunk = _convert_inline_dollars_to_formula(chunk)
        native_pages.append(f"<doclang>{chunk}</doclang>")

    return native_pages


def _resize_for_training(img: Image.Image, max_side: int = 1536) -> Image.Image:
    """Keep page images crisp while capping giant 20MP scans to save RAM during MLX training."""
    w, h = img.size
    longest = max(w, h)
    if longest <= max_side:
        return img.convert("RGB")
    scale = max_side / float(longest)
    return img.convert("RGB").resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)


def _generate_augmented_images(
    src_path: Path,
    out_dir: Path,
    stem: str,
    augment: bool = True,
) -> list[Path]:
    """Save normalized original + subtle photometric variants (preserving exact bbox coords)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(src_path) as raw_img:
        base = _resize_for_training(raw_img)

    saved: list[Path] = []
    orig_out = out_dir / f"{stem}_orig.png"
    base.save(orig_out, format="PNG")
    saved.append(orig_out)

    if not augment:
        return saved

    variants: list[tuple[str, Image.Image]] = [
        ("bright", ImageEnhance.Brightness(base).enhance(1.08)),
        ("dim", ImageEnhance.Brightness(base).enhance(0.91)),
        ("hi_contrast", ImageEnhance.Contrast(base).enhance(1.18)),
        ("soft_blur", base.filter(ImageFilter.GaussianBlur(radius=0.6))),
        ("sharp", ImageEnhance.Sharpness(base).enhance(1.4)),
    ]
    for suffix, img_var in variants:
        p = out_dir / f"{stem}_{suffix}.png"
        img_var.save(p, format="PNG")
        saved.append(p)

    return saved


def build_training_dataset(
    dataset_dir: Path = DATASET_DIR,
    out_dir: Path = RUN_DIR / "data",
    augment: bool = True,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    img_out_dir = out_dir / "images"
    train_rows: list[dict[str, Any]] = []
    val_rows: list[dict[str, Any]] = []
    summary: dict[str, Any] = {"train_docs": [], "holdout_docs": [], "train_pages": 0, "train_rows": 0}
    if not dataset_dir.exists():
        (out_dir / "train.jsonl").write_text("", encoding="utf-8")
        (out_dir / "valid.jsonl").write_text("", encoding="utf-8")
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return summary

    for sample_dir in sorted(dataset_dir.iterdir()):
        meta_file = sample_dir / "meta.json"
        if not meta_file.is_file():
            continue
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        doc_id = meta["doc_id"]
        split = meta.get("split", "train")

        corr_doclang_path = sample_dir / "corrected" / "output.doclang.txt"
        pages = sorted((sample_dir / "pages").glob("*.png"))
        if not corr_doclang_path.is_file() or not pages:
            continue

        native_pages = to_native_doclang_pages(corr_doclang_path.read_text(encoding="utf-8"))
        if split == "holdout":
            summary["holdout_docs"].append({"doc_id": doc_id, "pages": len(pages)})
            continue

        if len(native_pages) != len(pages):
            print(
                f"[WARN] {doc_id}: {len(pages)} page image(s) vs {len(native_pages)} DocLang page(s); "
                "pairing min count."
            )

        summary["train_docs"].append({"doc_id": doc_id, "pages": min(len(pages), len(native_pages))})
        for idx, (page_png, target_doclang) in enumerate(zip(pages, native_pages), start=1):
            summary["train_pages"] += 1
            stem = f"{doc_id}_p{idx:02d}"
            img_paths = _generate_augmented_images(page_png, img_out_dir, stem, augment=augment)

            # Use the clean original for quick sanity validation, and all variants for training
            val_rows.append(
                {
                    "images": [str(img_paths[0])],
                    "messages": [
                        {"role": "user", "content": "<doclang>"},
                        {"role": "assistant", "content": target_doclang},
                    ],
                }
            )
            for p in img_paths:
                train_rows.append(
                    {
                        "images": [str(p)],
                        "messages": [
                            {"role": "user", "content": "<doclang>"},
                            {"role": "assistant", "content": target_doclang},
                        ],
                    }
                )

    summary["train_rows"] = len(train_rows)
    train_text = ("\n".join(json.dumps(r, ensure_ascii=False) for r in train_rows) + "\n") if train_rows else ""
    val_text = ("\n".join(json.dumps(r, ensure_ascii=False) for r in val_rows) + "\n") if val_rows else ""
    (out_dir / "train.jsonl").write_text(train_text, encoding="utf-8")
    (out_dir / "valid.jsonl").write_text(val_text, encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-augment", action="store_true")
    args = parser.parse_args()
    info = build_training_dataset(augment=not args.no_augment)
    print(json.dumps(info, indent=2))
