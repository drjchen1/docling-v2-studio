# Docling v2 Studio

**Docling v2 Studio** is a local-first workbench and **STEM Course RAG & Study Hub** that converts handwritten lecture notes, scanned PDFs, and mixed documents (with hand-drawn sketches or computer-generated plots) into **WCAG 2.2 AA accessible** formats—powered by **[Docling v2](https://docling.ai/)**, **Apple Silicon MLX**, and optional **local Ollama specialists**.

Everything runs **100% locally on your own computer** (designed and benchmarked on an **8 GB Apple Silicon Mac**): no cloud uploads, no API keys, and full human-in-the-loop editing over Docling's spatial `DoclingDocument` AST.

- **Step-by-step user & accessibility guide:** **[HELP.md](HELP.md)**

---

## Key Capabilities

### 1. Two-Speed Hybrid STEM Recognition (Fast *and* Accurate on 8 GB RAM)
- **Stage A — Fast Structural Skeleton (`Granite-Docling V2 · 500M MLX`):** Builds the full `DoclingDocument` reading-order tree, section headings, inline vs. display equations, structured tables, cropped figures, and normalized `(page, bbox)` coordinates in a few seconds per page (~1.5 GB RAM).
- **Stage B — Selective High-Res Crop Specialist (`qwen3.5:0.8b-mlx` / `qwen3-vl` / `qwen2.5vl` via Ollama):** Automatically flags suspicious blocks (2×2 matrices, multi-line `aligned` derivations, unbalanced LaTeX braces, nested integral/radical misreads, or `&` → `ζ`/`\xi` confusions) and re-reads *only* their padded high-resolution bounding-box crops (~3s per crop with `qwen3.5:0.8b-mlx`, auto-unloading RAM right after).
- **Additional Built-In Pipelines:**
  - **Granite-Docling V2 (`2B · 4-bit MLX` or `Full BF16`)** for end-to-end heavy VLM runs
  - **Personal MLX LoRA (`500M`)** for custom handwriting adapters trained on your own notes
  - **Docling Standard Multi-Stage Pipeline** (`RapidOCR` + `Formula Enrichment` + `TableFormer`)

### 2. Smart Context-Grounded Figure Pipeline
Every extracted `PictureItem` stores rich accessibility metadata natively inside `DoclingDocument` (`PictureMeta`):
- **Automatic classification:** Distinguishes hand-drawn function graphs and schematics from computer-generated bar, line, scatter, and pie charts.
- **Context-grounded `alt` + Long Visual Descriptions:** Combines figure crops with surrounding `DoclingDocument` headings, captions, and equations so descriptions use the author's exact mathematical notation (`\(y = x\sqrt{1+x^2}\)` on `\([0, \sqrt{3}]\)`), while sanitizing `img[alt]` to clean spoken plain text (no `"Image of..."` prefixes or raw LaTeX delimiters).
- **Chart-to-Table extraction:** When enriching computer-generated charts with a local VLM, extracts a screen-reader-navigable HTML data `<table>` (`<th scope="col/row">`) inside an expandable `<details>` disclosure.

### 3. Live WCAG 2.2 AA Auditor & One-Click Auto-Remediation
- Audits every document against STEM accessibility rules:
  - **1.1.1 Non-text Content:** Meaningful plain-text figure `alt`, expandable long descriptions for complex STEM visuals, and data tables for charts.
  - **1.3.1 & 2.4.6 Structure & Headings:** Sequential non-skipping heading hierarchy (`h1 → h2 → h3`), repaired heading OCR glitches, stray `"Other"` figure-artifact cleanup, and `<th scope="col|row">` table headers.
  - **4.1.2 Accessible Math:** Balanced LaTeX braces and environments so MathJax Assistive MathML and W3C MathML screen-reader speech never fail silently.
- Includes a live **WCAG Readiness Bar** with **Auto-fix WCAG**, **Enrich Figures**, **Refine Flagged Crops**, and **Locate** buttons that highlight the exact block on the scanned page.

### 4. "Write Once (`DoclingDocument`), Publish Everywhere"
From a single verified document, export to:
- **Accessible Web Reader (`.html`):** Standalone WCAG 2.2 AA HTML5 with skip link, auto-generated Table of Contents, MathJax 3 + Assistive MathML, expandable figure descriptions/tables, and a **Reader Preferences** toolbar (Auto / Light / Dark / High-Contrast themes, Sans / Serif / Dyslexia-friendly Wide fonts, `100%–150%` text scaling, and WCAG 1.4.12 text spacing).
- **Accessible EPUB 3.3 eBook (`.epub`):** Reflowable OCF 3.3 package with **native W3C MathML** (`<math xmlns="http://www.w3.org/1998/Math/MathML" alttext="...">`), `nav.xhtml` TOC + landmarks, packaged figure PNGs, and **EPUB Accessibility 1.1** metadata—works offline in Apple Books, Thorium Reader, VoiceOver, and NVDA.
- **Canvas / Brightspace / Moodle Ready Snippet (`.lms.html` + 1-click `Copy for LMS`):** Sanitizer-safe, inline-styled HTML fragment (no `<head>`, `<style>`, `<script>`, or `class` attributes) ready to paste directly into an LMS HTML editor.
- **Archival & Authoring Formats:** Unmodified Docling Native HTML (`.native.html`), clean Markdown (`.md`), compilable Overleaf LaTeX (`.tex`), DocLang markup (`.doclang.txt`), and lossless `DoclingDocument` JSON (`.json`).

### 5. Human-in-the-Loop Ground Truth Editor & LoRA Calibration
- Edit blocks side-by-side against synced bounding-box overlays on the original scan.
- Per-block **Re-read crop** button (with inline cropped handwriting preview), **Merge ↑**, live MathJax preview, interactive **table cell grid editor**, and **3-field figure accessibility editor** (Visible Caption, Short Plain-Text Alt, Long Visual Description).
- Built-in **10-document Handwriting Calibration Corpus** (`/corpus`) and **Apple Silicon MLX LoRA** training scripts (`training/`) for personal handwriting adaptation.

### 6. Course Hub: Opt-In Hybrid RAG, Cited Scan Q&A, Study Generators & Local MCP
- **Opt-In Course Collections (`data/library.sqlite`):** Organize converted lectures into courses (e.g., `MATH 240 · Differential Equations`). Nothing is indexed unless you click **`+ Add to Course`**—and any later edits in Ground Truth Editor automatically re-sync indexed chunks in <0.1s.
- **Structure- & Math-Aware Hybrid Search:** Uses Docling's `HierarchicalChunker` + `PictureMeta` figure chunks with Reciprocal Rank Fusion over SQLite `FTS5` BM25, exact LaTeX/symbol token boosting, and optional Ollama dense embeddings.
- **Click-to-Handwriting Citations:** Inline `[1 · Lecture p.X]` pills in Q&A answers and study guides load the cited document in the left pane, navigate to the exact page, and highlight the matching handwritten bounding box.
- **STEM Study Generators (Publish Everywhere):** Generate **Summary & Formula Sheets**, **Practice Problems** with accessible collapsible `<details>` worked solutions, and **Exam Review & Study Guides**—and export any generated guide directly to **Accessible Web Reader (`.html`)**, **Accessible EPUB 3 (`.epub` with native W3C MathML)**, **Canvas / LMS (`Copy for LMS`)**, **Markdown (`.md`)**, or **Overleaf LaTeX (`.tex`)**.
- **External AI Tool Access (Local MCP Server):** Connect Antigravity, Claude Desktop, or Cursor directly to your local course library via `backend/mcp_server.py` (`list_courses`, `search_course_notes`, `get_course_document`, `list_study_guides`, `get_study_guide`).

---

## Quick Start

### Prerequisites
- **Python 3.11+** (3.12–3.14 supported)
- **macOS on Apple Silicon** recommended for `mlx-vlm` acceleration (runs via PyTorch/CPU on Linux/Windows/Intel Macs)
- *(Optional, recommended for Crop Re-Read, VLM Figure Descriptions, Course Q&A & Study Guides)* **[Ollama](https://ollama.com/)**:
  ```bash
  ollama pull qwen3.5:0.8b-mlx   # Fast high-res equation/handwriting crop specialist (~1.2 GB)
  ollama pull qwen3.5:4b-mlx     # Grounded STEM Course Q&A & Study Generator (~3.7 GB)
  ```

### Installation

```bash
git clone https://github.com/drjchen1/docling-v2-studio.git
cd docling-v2-studio

python3 -m venv .venv
.venv/bin/pip install --upgrade pip -r requirements.txt

# On Apple Silicon Macs, install MLX acceleration:
.venv/bin/pip install -r requirements-mlx.txt
```

### Launch the Studio

```bash
./run.sh
```

Open **http://127.0.0.1:8000** in your browser (or run on a custom port with `PORT=8080 ./run.sh`).

> **First-run note:** On your first conversion, Docling automatically downloads and caches `ibm-granite/granite-docling-v2-500m` (~1 GB) from Hugging Face. All subsequent runs work completely offline.

---

## Memory Management on 8 GB Macs

Docling v2 Studio is engineered to avoid unified-memory swap thrashing on 8 GB laptops:
1. **Automatic model handoff:** Before calling Ollama for VLM figure enrichment or hybrid crop re-reading on machines with ≤ 10 GB RAM, Studio unloads the cached Docling MLX pipeline and clears Metal/MPS caches, then passes `keep_alive: 0` on the final Ollama request so Ollama releases RAM immediately afterward.
2. **Manual release anytime:** Click **Free RAM** in the top toolbar to unload cached weights.
3. **Page range slicing:** Use **Options → PDF page range** (e.g., `1-3`) when previewing long lecture packets.

---

## Running Tests

```bash
PYTHONPATH=. .venv/bin/python tests/test_backend.py
node --check frontend/app.js
```

---

## Project Structure

```text
docling-v2-studio/
├── run.sh                      # Starts local FastAPI + Uvicorn server
├── requirements.txt            # Core backend, Docling v2, PDF/image, and MathML dependencies
├── requirements-mlx.txt        # Apple Silicon MLX VLM runtime (mlx-vlm)
├── HELP.md                     # End-to-end user, accessibility, LMS & EPUB guide
├── backend/
│   ├── app.py                  # FastAPI routes, static UI & asset endpoints
│   ├── converter.py            # Docling v2 Standard/VLM pipelines & XML-resilient deserializer
│   ├── accessibility.py        # WCAG 2.2 AA auditor, auto-remediator & figure enrichment
│   ├── crop_specialist.py      # Two-speed suspicious-block detector & Ollama crop OCR
│   ├── exporters.py            # Accessible STEM Reader HTML, Markdown, LaTeX & layout extractors
│   ├── publishers.py           # OCF 3.3 EPUB (native W3C MathML) & Canvas/LMS HTML exporters
│   ├── rag_store.py            # SQLite FTS5 + Math + Vector Course RAG store & cited Q&A
│   ├── study_generator.py      # STEM Study Generators & HTML/EPUB/LMS/MD/LaTeX study publishers
│   ├── mcp_server.py           # Zero-dependency stdio MCP server for external AI tools
│   └── dataset.py              # Ground Truth block/table/figure patching & paired dataset store
├── frontend/
│   ├── index.html              # Semantic HTML5 split-pane workbench & native modal dialogs
│   ├── styles.css              # Light/dark/high-contrast & forced-colors-safe stylesheet
│   └── app.js                  # Vanilla ES module UI, bbox sync, Reader bar & Ground Truth Editor
├── corpus/                     # 10 printable STEM calibration sheets & manifest
├── scripts/
│   └── build_corpus.py         # Generator for the 10-document STEM calibration corpus
├── training/
│   ├── prepare_dataset.py      # Builds per-page DocLang JSONL with photometric augmentations
│   ├── train_lora.py           # 8 GB-safe MLX LoRA fine-tuning script for Granite-Docling 500M
│   └── evaluate.py             # Holdout CER / similarity evaluator
└── tests/
    └── test_backend.py         # End-to-end pipeline, WCAG, EPUB 3 XML/ZIP & hybrid crop tests
```

---

## Lineage & License

Evolved alongside **[Ink2Web Lite](https://github.com/drjchen1/Ink2Web-Lite)** to explore pure `DoclingDocument` AST workflows, native WCAG 2.2 AA auditing, two-speed hybrid recognition, and multi-format accessible publishing (HTML5 Reader, EPUB 3, Canvas/LMS, and LaTeX).

Released under the open educational license in **[LICENSE](LICENSE)** (© 2026 Kuan-Hua Chen).
