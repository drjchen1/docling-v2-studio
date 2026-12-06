# Docling v2 Studio — User & Accessibility Guide

Welcome to **Docling v2 Studio**. This guide walks through converting handwritten STEM notes (PDF scans, tablet exports, or phone photos with hand-drawn or computer-generated figures) into verified **WCAG 2.2 AA** accessible formats.

---

## Contents

1. [Choosing a Pipeline & Options](#1-choosing-a-pipeline--options)
2. [Navigating the Split Workbench](#2-navigating-the-split-workbench)
3. [WCAG 2.2 AA Readiness Bar & Auto-Fixes](#3-wcag-22-aa-readiness-bar--auto-fixes)
4. [Making Hand-Drawn & Computer Figures Accessible](#4-making-hand-drawn--computer-figures-accessible)
5. [Touching Up Notes with the Ground Truth Editor & Crop Re-Read](#5-touching-up-notes-with-the-ground-truth-editor--crop-re-read)
6. [Publishing to Web Reader, EPUB 3, Canvas / LMS & Overleaf](#6-publishing-to-web-reader-epub-3-canvas--lms--overleaf)
7. [Optional: Calibrating a Personal Handwriting LoRA Model](#7-optional-calibrating-a-personal-handwriting-lora-model)
8. [Troubleshooting & 8 GB Mac Tips](#8-troubleshooting--8-gb-mac-tips)

---

## 1. Choosing a Pipeline & Options

1. Click **Open file** in the left pane (or drag and drop a `.pdf`, `.png`, `.jpg`, `.webp`, `.docx`, `.pptx`, or `.html` file onto the dropzone).
2. Select a conversion pipeline in the top bar:
   - **Granite-Docling V2 (500M) *(Recommended Default)*:** Fastest full-page layout, inline/display math segmentation, table structure, and bounding-box detection (~3–6s/page on Apple Silicon MLX, ~1.5 GB RAM). Pair this with **Auto-refine flagged crops** or interactive **Re-read crop** for the best speed-to-accuracy balance.
   - **Granite-Docling V2 (2B · 4-bit MLX / Full BF16):** Stronger end-to-end handwriting and dense matrix reasoning, at slower full-page speed.
   - **Standard (Layout + OCR + Formula):** Modular Docling pipeline best suited for typeset PDFs mixed with printed equations and tables.
3. Click **Options** to configure:
   - **PDF page range:** Enter a single page (`2`) or range (`1-4`) to test subsets of large PDFs quickly.
   - **Auto-refine flagged crops (Two-Speed Hybrid OCR):** Runs the fast 500M full-page skeleton first, then automatically crops any flagged equations, matrices, or OCR glitches and re-reads them with your local Ollama vision model (`qwen3.5:0.8b-mlx` recommended).
   - **Figure accessibility mode:**
     - *Context-Grounded AST (Default, 0 extra RAM):* Uses surrounding captions, headings, and equations in `DoclingDocument` to build plain-text `alt` attributes and expandable long descriptions instantly.
     - *Local Vision Specialist via Ollama:* Sends each figure crop + surrounding note context to your local Ollama VLM for detailed visual descriptions and automatic chart-to-table extraction.
   - **Auto-remediate WCAG 2.2 AA structure:** Automatically repairs skipped heading levels (`h1 → h4` becomes `h1 → h2`), promotes headerless top table rows to `<th scope="col">`, removes stray `"Other"` OCR artifacts beneath figures, closes simple unclosed LaTeX braces, and strips raw LaTeX from `img[alt]`.
4. Click **Convert** (or **Re-run pipeline** anytime to re-process an already uploaded file with new settings).

---

## 2. Navigating the Split Workbench

- **Left Pane (Original Scan & Bounding Boxes):**
  - Use **Prev / Next** to step through pages, toggle **Boxes** to show/hide semantic layout overlays (`Heading`, `Formula`, `Table`, `Figure`, `Text`), and adjust **Zoom**.
  - Clicking any colored box on the scan highlights and scrolls to the matching block in the **Rendered (MathJax)** view.
- **Right Pane (Multi-Format Inspector & Reader Controls):**
  - Switch between **This page** and **Full doc** in the top-right toggle.
  - Inside **Rendered (MathJax)**, use the **Reader Preferences** bar to preview:
    - **Font:** `Sans-serif`, `Serif`, or `Wide (Dyslexia-friendly)`
    - **Size:** `100%`, `115%`, or `130%`
    - **WCAG Spacing:** Applies WCAG 1.4.12 text spacing (`1.8` line height, `0.12em` letter spacing, `0.16em` word spacing, `2em` paragraph spacing)
    - **High Contrast:** Previews high-contrast black/white/yellow accessible colors
    - **Expand Descriptions:** Opens or collapses all `<details>` figure descriptions and chart data tables at once.

---

## 3. WCAG 2.2 AA Readiness Bar & Auto-Fixes

Whenever a job is open, the **WCAG 2.2 AA** bar appears directly above the output tabs:

- **`✓ Pass` (100%):** All automated STEM accessibility checks passed.
- **`! Review` / `✕ Issues`:** Expand **Inspect accessibility items** to see each finding with its WCAG criterion (`1.1.1`, `1.3.1`, `2.4.6`, `4.1.2`), page number, and a **Locate** button that highlights both the scan region and the corresponding block.
- **One-click actions (no full-page re-OCR needed):**
  - **Refine Flagged Crops:** Sends suspicious equations, matrices, or OCR glitches to your local Ollama VLM and rebuilds all exports.
  - **Enrich Figures (VLM):** Generates context-grounded visual descriptions (and chart data tables) for all figures.
  - **Auto-fix WCAG:** Applies deterministic structural fixes to headings, table headers, formula braces, and figure `alt` attributes.

---

## 4. Making Hand-Drawn & Computer Figures Accessible

Screen readers handle `<img alt="...">` and `<details>` differently:
- **`img[alt]` (Short Alt Text):** Announced as a single unformatted string—so it should be concise (≤ 150 chars), plain text, free of `"Image of..."` / `"Picture of..."` prefixes, and **free of raw `$...$` LaTeX commands** (e.g., write `Shaded area under y = x*sqrt(1+x^2) on [0, sqrt(3)]`).
- **Expandable Visual Description (`<details>`):** Supports full **MathJax `\(...\)`**, allowing sighted and screen-reader users to explore axes, intercepts, arrows, asymptotes, and manifolds with Assistive MathML.
- **Computer-Generated Charts:** When **Enrich Figures (VLM)** detects a bar, line, scatter, or pie chart with readable values, it attaches an **Accessible data table** disclosure (`<table role="region"><th scope="col">...`) right beneath the figure.

You can review and trigger per-figure VLM descriptions in the **Figures & Stats** tab, or edit all three fields manually in the **Ground Truth Editor** tab.

---

## 5. Touching Up Notes with the Ground Truth Editor & Crop Re-Read

Open the **Ground Truth Editor** tab to refine any part of the conversion:

1. **Paragraphs & Inline Math:** Inline equations appear merged inside paragraphs using `$...$` (e.g., `Suppose $f$ is continuous on $[a,b]$.`), with a live MathJax preview underneath.
2. **Flagged Blocks & `Re-read crop`:**
   - Blocks where the 500M model likely misread a matrix, integral, or word display an amber **`!`** badge.
   - Click **Re-read crop** on any text, heading, list, or formula card to crop just that bounding box from the scan and re-transcribe it with Ollama in ~3 seconds. A crisp preview strip of the cropped handwriting appears right above the text box so you can verify it immediately.
3. **Splitting, Merging & Reordering:**
   - Click **Merge ↑** to join a split fragment or formula into the block above it (automatically wrapping standalone formulas in `$...$`).
   - Use **↑ / ↓**, **Delete**, **+ Add block**, or the block-type dropdown (`Title`, `Heading`, `Paragraph`, `Formula`, `List Item`, `Caption`, `Code`, `Footnote`) to adjust structure.
4. **Editable Tables:** Table blocks render as an interactive row/column grid—click any cell to fix a misread number or header while highlighting the table on the scan.
5. **Editable Figures:** Picture blocks display a thumbnail preview plus separate inputs for **Visible Figure Caption**, **Short Alt Text**, and **Long Visual Description**.
6. **Live Sync Across Views & Exports:** Switching to any other tab (**Rendered**, **Markdown**, **LaTeX**, etc.), clicking **Export** / **Copy for LMS**, or clicking **Apply to Views & Exports** automatically rebuilds all live views and downloadable files from your edits (while keeping the original untouched raw baseline intact for **Reset to raw** and Ground Truth training diffs).
7. **Saving Ground Truth:** Choose a **Corpus ID** (or `Custom document ID…`) and click **Save Ground Truth** to persist paired `raw/` and `corrected/` files under `dataset/<doc_id>/`.

---

## 6. Publishing to Web Reader, EPUB 3, Canvas / LMS & Overleaf

Click **Export** in the top bar (or use the download links after saving Ground Truth):

- **Accessible Web Reader (`.html`):** Single self-contained HTML5 file with embedded figures, TOC, Assistive MathML, and interactive Reader Preferences—ideal for posting as a standalone file or opening in any browser.
- **Accessible EPUB 3 eBook (`.epub`):** Open directly in **Apple Books** (macOS/iOS) or **[Thorium Reader](https://www.edrlab.org/software/thorium-reader/)** (macOS/Windows/Linux). Equations are encoded as native W3C MathML (`<math>`) so they reflow at 400%+ zoom and read aloud offline with **VoiceOver** and **NVDA**.
- **Canvas / Brightspace / Moodle (`Copy for LMS` or `.lms.html`):**
  1. Click **Copy for LMS** in the Studio toolbar (or inside **Export**).
  2. In Canvas, open a Page, Assignment, or Announcement → click the **`</>` (Switch to HTML Editor)** icon in the bottom-right corner of the Rich Content Editor.
  3. Paste (`Cmd/Ctrl+V`) and click **Save**. Headings, inline styles, tables, collapsible figure descriptions, and `\(...\)` / `\[...\]` equations render natively without being stripped by the LMS sanitizer.
- **LaTeX (`.tex`) & Markdown (`.md`):** Ready for Overleaf, Pandoc, Quarto, or Git notes.

---

## 7. Optional: Calibrating a Personal Handwriting LoRA Model

If you convert many pages in your own handwriting and want the fast 500M model to learn your personal penmanship:

1. Click **Corpus** in the top bar → **Open full printable corpus index ↗** (`/corpus`) to view the 10 reference STEM sheets (`doc01`–`doc08` Train, `doc09`–`doc10` Holdout).
2. Hand-copy 6–8 training sheets, scan them, convert them with **500M**, polish any errors in the **Ground Truth Editor**, and click **Save Ground Truth** (`Split: Train`). Convert `doc09`/`doc10` and save them under `Holdout Test`.
3. Run the 8 GB-safe Apple Silicon MLX LoRA trainer from your terminal:
   ```bash
   .venv/bin/python training/train_lora.py --train-vision
   ```
   This builds photometrically augmented per-page DocLang pairs, runs completion-masked LoRA (`rank=4`, `--grad-checkpoint`, `--max-memory-gb 5.5`), and exports your fused adapter to `models/local--granite-docling-v2-500m-personal-mlx`.
4. Restart `./run.sh`—**Granite-Docling V2 (500M · Personal LoRA)** will automatically appear in the **Pipeline** dropdown!

---

## 8. Troubleshooting & 8 GB Mac Tips

- **`Enrich Figures (VLM)` or `Re-read crop` says no Ollama VLM found:**
  Make sure the [Ollama](https://ollama.com/) app is running and pull a compact vision model:
  ```bash
  ollama pull qwen3.5:0.8b-mlx
  ```
  Then refresh the browser (`Cmd+R`) so `/api/info` detects it.
- **Keeping memory usage low on an 8 GB Mac:**
  - Close heavy browser tabs when running the 2B pipeline.
  - Prefer **500M** + **Refine Flagged Crops (`qwen3.5:0.8b-mlx`)**—both models use ~1.2–1.5 GB each and never stay loaded in RAM at the same time.
  - Click **Free RAM** in the top bar whenever you're done converting and just editing or exporting.
- **Changes not appearing after an update:**
  Stop the server (`Ctrl+C`), restart `./run.sh`, and hard-refresh the browser (`Cmd+Shift+R`).
