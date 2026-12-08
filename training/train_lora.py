"""Run safe Apple Silicon MLX LoRA fine-tuning of Granite-Docling V2 (500M) on personal handwriting."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUN_DIR = PROJECT_ROOT / "training" / "runs" / "latest"
EXPORT_DIR = PROJECT_ROOT / "models" / "local--granite-docling-v2-500m-personal-mlx"


def main() -> None:
    parser = argparse.ArgumentParser(description="LoRA fine-tune Granite-Docling V2 500M with MLX.")
    parser.add_argument("--model", default="ibm-granite/granite-docling-v2-500m")
    parser.add_argument("--iters", type=int, default=24)
    parser.add_argument("--lora-rank", type=int, default=4)
    parser.add_argument("--lora-alpha", type=float, default=8.0)
    parser.add_argument("--learning-rate", type=float, default=2e-5)
    parser.add_argument("--max-memory-gb", type=float, default=5.5)
    parser.add_argument("--max-seq-length", type=int, default=2560)
    parser.add_argument("--train-vision", action="store_true", help="Also adapt vision projector/tower (best with >= 6 training docs).")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-prepare", action="store_true")
    args = parser.parse_args()

    py = sys.executable
    if not args.skip_prepare:
        subprocess.run([py, str(PROJECT_ROOT / "training" / "prepare_dataset.py")], check=True)

    data_dir = RUN_DIR / "data"
    summary_file = data_dir / "summary.json"
    if summary_file.is_file():
        summary = json.loads(summary_file.read_text(encoding="utf-8"))
        if int(summary.get("train_rows") or 0) <= 0:
            raise SystemExit(
                "No 'Train' ground-truth samples found in dataset/. "
                "Convert at least one scan, save it in Ground Truth Editor (Split: Train), and retry."
            )

    adapter_dir = RUN_DIR / "adapters"
    adapter_dir.mkdir(parents=True, exist_ok=True)
    EXPORT_DIR.parent.mkdir(parents=True, exist_ok=True)
    export_staging = RUN_DIR / "exported_model"
    if export_staging.exists():
        shutil.rmtree(export_staging)

    cmd = [
        py,
        "-m",
        "mlx_vlm",
        "train",
        "--task",
        "vlm",
        "--algorithm",
        "sft",
        "--model",
        args.model,
        "--data",
        str(data_dir),
        "--train-split",
        "train",
        "--validation-split",
        "valid",
        "--train-type",
        "lora",
        "--train-on-completions",
        "--lora-rank",
        str(args.lora_rank),
        "--lora-alpha",
        str(args.lora_alpha),
        "--lora-dropout",
        "0.05",
        "--batch-size",
        "1",
        "--iters",
        str(args.iters),
        "--learning-rate",
        str(args.learning_rate),
        "--lr-schedule",
        "cosine_decay",
        "--warmup-steps",
        "3",
        "--min-learning-rate",
        "2e-6",
        "--grad-checkpoint",
        "--grad-clip",
        "1.0",
        "--max-seq-length",
        str(args.max_seq_length),
        "--max-memory-gb",
        str(args.max_memory_gb),
        "--steps-per-report",
        "4",
        "--steps-per-eval",
        "12",
        "--steps-per-save",
        str(args.iters),
        "--output-path",
        str(adapter_dir / "adapters.safetensors"),
        "--export-model-path",
        str(export_staging),
        "--progress-file",
        str(RUN_DIR / "progress.jsonl"),
    ]
    if args.train_vision:
        cmd.append("--train-vision")
    if args.dry_run:
        cmd.append("--dry-run")

    print("Running:", " ".join(cmd))
    subprocess.run(cmd, check=True)

    # Atomically swap staged model into EXPORT_DIR only after training succeeds
    if not args.dry_run and export_staging.is_dir():
        if EXPORT_DIR.exists():
            shutil.rmtree(EXPORT_DIR)
        shutil.move(str(export_staging), str(EXPORT_DIR))
        print(f"Exported Personal LoRA model to {EXPORT_DIR}")


if __name__ == "__main__":
    main()
