"""Automated verification tests for Docling v2 Studio backend and exporters."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from backend import app as app_module
from backend.converter import (
    ConversionConfig,
    DoclingStudioService,
    parse_page_range,
    sanitize_doclang_xml,
)
from backend.dataset import DatasetStore


def test_parse_page_range() -> None:
    assert parse_page_range(None) is None
    assert parse_page_range("") is None
    assert parse_page_range("2") == (2, 2)
    assert parse_page_range("1-3") == (1, 3)
    for bad in ("0", "3-1", "abc", "1-2-3"):
        try:
            parse_page_range(bad)
            raise AssertionError(f"Expected ValueError for {bad!r}")
        except ValueError:
            pass


def test_api_info_and_html_conversion_end_to_end() -> None:
    """Verify FastAPI endpoints, real Docling v2 conversion, exports, history, and unload."""
    with tempfile.TemporaryDirectory() as tmp:
        orig_service = app_module.service
        app_module.service = DoclingStudioService(data_dir=Path(tmp))
        try:
            client = TestClient(app_module.app)

            # 1. Index page, icons & runtime info
            r_idx = client.get("/")
            assert r_idx.status_code == 200
            assert "Docling v2 Studio" in r_idx.text
            assert client.get("/favicon.ico").status_code == 200
            assert client.get("/apple-touch-icon.png").status_code == 204
            assert client.get("/apple-touch-icon-precomposed.png").status_code == 204

            r_info = client.get("/api/info")
            assert r_info.status_code == 200
            info = r_info.json()
            assert "hardware" in info
            pipe_ids = {p["id"] for p in info["pipelines"]}
            assert {"granite_docling_v2_500m", "granite_docling_v2_2b", "standard", "granite_docling"}.issubset(pipe_ids)

            # 2. Convert a real HTML document through Docling v2 (no giant model download needed for HTML backend)
            sample_html = b"""<!DOCTYPE html>
            <html><body>
              <h1>Quadratic Formula Notes</h1>
              <p>For ax^2 + bx + c = 0, the roots are given below.</p>
              <table>
                <thead><tr><th>Coefficient</th><th>Meaning</th></tr></thead>
                <tbody><tr><td>a</td><td>Quadratic term</td></tr></tbody>
              </table>
              <ul><li>First point</li><li>Second point</li></ul>
            </body></html>"""

            r_conv = client.post(
                "/api/convert",
                files={"file": ("sample_notes.html", sample_html, "text/html")},
                data={"pipeline": "standard", "do_ocr": "false", "do_formula_enrichment": "false"},
            )
            assert r_conv.status_code == 200, r_conv.text
            payload = r_conv.json()
            job_id = payload["job_id"]
            assert payload["filename"] == "sample_notes.html"
            assert "Quadratic Formula Notes" in payload["outputs"]["markdown"]
            assert "Quadratic Formula Notes" in payload["outputs"]["accessible_html"]
            assert r"\documentclass" in payload["outputs"]["latex"]
            assert isinstance(payload["outputs"]["json"], dict)

            # 3. Verify all export download endpoints
            for fmt in ("html", "native_html", "md", "tex", "doclang", "json"):
                r_exp = client.get(f"/api/jobs/{job_id}/export/{fmt}")
                assert r_exp.status_code == 200, f"Export {fmt} failed: {r_exp.text}"
                assert len(r_exp.content) > 0

            # 4. Verify history listing, fetch, reconvert, and delete
            r_list = client.get("/api/jobs")
            assert r_list.status_code == 200
            assert any(j["job_id"] == job_id for j in r_list.json()["jobs"])

            r_get = client.get(f"/api/jobs/{job_id}")
            assert r_get.status_code == 200
            assert r_get.json()["job_id"] == job_id

            r_reconv = client.post(
                f"/api/jobs/{job_id}/reconvert",
                data={"pipeline": "standard", "do_ocr": "false", "do_formula_enrichment": "false"},
            )
            assert r_reconv.status_code == 200, r_reconv.text
            assert r_reconv.json()["job_id"] != job_id

            # 5. Unload RAM endpoint
            r_unload = client.post("/api/unload")
            assert r_unload.status_code == 200
            assert r_unload.json()["unloaded"] is True

            # 6. Delete job
            r_del = client.delete(f"/api/jobs/{job_id}")
            assert r_del.status_code == 200
            assert client.get(f"/api/jobs/{job_id}").status_code == 404
        finally:
            app_module.service = orig_service


def test_converter_config_builds_all_pipelines() -> None:
    """Confirm standard and Granite-Docling V2 VLM converters instantiate cleanly."""
    with tempfile.TemporaryDirectory() as tmp:
        models_dir = Path(__file__).resolve().parent.parent / "models"
        svc = DoclingStudioService(data_dir=Path(tmp), models_dir=models_dir)
        for pid in ("standard", "granite_docling_v2_500m", "granite_docling_v2_2b", "granite_docling"):
            cfg = ConversionConfig(pipeline=pid)  # type: ignore[arg-type]
            conv, engine = svc._build_converter(cfg)
            assert conv is not None
            assert engine in ("standard", "mlx", "auto_inline", "transformers")
        if (models_dir / "local--granite-docling-v2-2b-mlx-4bit" / "config.json").is_file():
            cfg = ConversionConfig(pipeline="granite_docling_v2_2b_mlx_4bit")
            conv, engine = svc._build_converter(cfg)
            assert conv is not None
            assert engine == "mlx-4bit"
        if (models_dir / "local--granite-docling-v2-500m-personal-mlx" / "config.json").is_file():
            cfg = ConversionConfig(
                pipeline="granite_docling_v2_500m_personal_mlx",
                do_picture_classification=True,
            )
            conv, engine = svc._build_converter(cfg)
            assert conv is not None
            assert engine == "mlx-personal-lora"
            # Ensure auxiliary stages keep artifacts_path=None while VLM stage gets vlm_artifacts_path=models_dir
            from docling.datamodel.base_models import InputFormat

            pdf_opt = conv.format_to_options[InputFormat.PDF].pipeline_options
            assert pdf_opt.artifacts_path is None
            assert getattr(pdf_opt, "vlm_artifacts_path", None) == models_dir

        # Also unit-test ResilientVlmPipeline scoping directly without network downloads
        from unittest.mock import patch
        from backend.converter import LocalVlmPipelineOptions, ResilientVlmPipeline

        seen_paths: dict[str, object] = {}

        def _fake_pic_cls(self_cls, enabled, artifacts_path, options, accelerator_options, enable_remote_services=False):
            seen_paths["classifier_artifacts_path"] = artifacts_path
            self_cls.enabled = False

        def _fake_vlm_stage(self_vlm, enabled, enable_remote_services, artifacts_path, options, accelerator_options):
            seen_paths["vlm_artifacts_path"] = artifacts_path
            self_vlm.enabled = False

        with (
            patch("docling.pipeline.base_pipeline.DocumentPictureClassifier.__init__", _fake_pic_cls),
            patch("docling.pipeline.vlm_pipeline.VlmConvertModel.__init__", _fake_vlm_stage),
        ):
            opts = LocalVlmPipelineOptions(
                vlm_artifacts_path=Path(tmp),
                do_picture_classification=True,
            )
            pipe = ResilientVlmPipeline(opts)
            assert seen_paths["classifier_artifacts_path"] is None
            assert seen_paths["vlm_artifacts_path"] == Path(tmp)
            assert pipe.artifacts_path is None


def test_corpus_and_ground_truth_dataset_capture() -> None:
    """Verify corpus routes, editable block extraction, merging/editing, and paired raw/corrected saving."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        orig_service = app_module.service
        orig_store = app_module.dataset_store
        app_module.service = DoclingStudioService(data_dir=tmp_path / "data")
        app_module.dataset_store = DatasetStore(
            dataset_dir=tmp_path / "dataset",
            corpus_dir=app_module.CORPUS_DIR,
        )
        try:
            client = TestClient(app_module.app)

            # 1. Corpus index, manifest, and all 10 docs exist and serve cleanly
            assert client.get("/corpus").status_code == 200
            r_corpus = client.get("/api/corpus")
            assert r_corpus.status_code == 200
            corpus_items = r_corpus.json()["corpus"]
            assert len(corpus_items) == 10
            assert sum(1 for c in corpus_items if c["split"] == "train") == 8
            assert sum(1 for c in corpus_items if c["split"] == "holdout") == 2
            assert client.get("/corpus/doc01.html").status_code == 200
            assert client.get("/corpus/doc10.html").status_code == 200

            # 2. Convert a sample HTML doc, fetch editable blocks, edit & merge, save ground truth
            sample_html = b"""<!DOCTYPE html>
            <html><body>
              <h1>Fundamental Theorem of Calculus</h1>
              <p>If</p>
              <p>f(x) is continuous on [a, b]</p>
            </body></html>"""

            r_conv = client.post(
                "/api/convert",
                files={"file": ("doc01_handwritten.html", sample_html, "text/html")},
                data={"pipeline": "standard", "do_ocr": "false", "do_formula_enrichment": "false"},
            )
            assert r_conv.status_code == 200, r_conv.text
            job_id = r_conv.json()["job_id"]

            r_blocks = client.get(f"/api/jobs/{job_id}/blocks")
            assert r_blocks.status_code == 200
            blocks = r_blocks.json()["blocks"]
            assert len(blocks) >= 2

            # Merge last two blocks and add a display formula block
            merged = {
                "self_ref": blocks[-2]["self_ref"],
                "merged_refs": [blocks[-2]["self_ref"], blocks[-1]["self_ref"]],
                "page_no": blocks[-2]["page_no"],
                "label": "text",
                "text": "If $f(x)$ is continuous on $[a, b]$",
                "level": 1,
                "enumerated": False,
            }
            edited_blocks = blocks[:-2] + [
                merged,
                {
                    "self_ref": None,
                    "merged_refs": [],
                    "page_no": 1,
                    "label": "formula",
                    "text": r"\int_a^b f(x)\,dx = F(b) - F(a)",
                    "level": 1,
                    "enumerated": False,
                },
            ]

            r_save = client.post(
                "/api/dataset/save",
                json={
                    "job_id": job_id,
                    "doc_id": "doc01",
                    "split": "train",
                    "notes": "synthetic unit test",
                    "blocks": edited_blocks,
                },
            )
            assert r_save.status_code == 200, r_save.text
            saved = r_save.json()
            assert saved["meta"]["doc_id"] == "doc01"
            assert saved["meta"]["metrics"]["blocks_merged"] == 1
            assert saved["meta"]["metrics"]["blocks_added"] == 1
            assert r"\int_a^b f(x)\,dx = F(b) - F(a)" in saved["corrected_markdown"]

            # 3. Verify both raw and corrected artifacts are downloadable and corpus shows captured
            for variant in ("raw", "corrected"):
                for fmt in ("html", "json", "doclang", "md"):
                    r_dl = client.get(f"/api/dataset/doc01/download/{variant}/{fmt}")
                    assert r_dl.status_code == 200, f"Download {variant}/{fmt} failed"
                    assert len(r_dl.content) > 0

            r_corpus_after = client.get("/api/corpus")
            doc01_entry = next(c for c in r_corpus_after.json()["corpus"] if c["id"] == "doc01")
            assert doc01_entry["captured"] is True

            # 4. Verify custom training sample tracking & deletion via /api/corpus and DELETE /api/dataset/{doc_id}
            r_custom = client.post(
                "/api/dataset/save",
                json={
                    "job_id": job_id,
                    "doc_id": "custom_calc_01",
                    "split": "train",
                    "notes": "custom lecture scan",
                    "blocks": edited_blocks,
                },
            )
            assert r_custom.status_code == 200
            corpus_with_custom = client.get("/api/corpus").json()
            assert corpus_with_custom["saved_count"] == 2
            assert any(s["doc_id"] == "custom_calc_01" for s in corpus_with_custom["custom_samples"])

            r_del_custom = client.delete("/api/dataset/custom_calc_01")
            assert r_del_custom.status_code == 200
            assert client.get("/api/dataset/custom_calc_01").status_code == 404
            corpus_after_del = client.get("/api/corpus").json()
            assert corpus_after_del["saved_count"] == 1
            assert corpus_after_del["custom_samples"] == []

            # 5. Verify POST /api/dataset/{doc_id}/open restores a deleted job seamlessly
            assert client.delete(f"/api/jobs/{job_id}").status_code == 200
            assert client.get(f"/api/jobs/{job_id}").status_code == 404
            r_reopen = client.post("/api/dataset/doc01/open")
            assert r_reopen.status_code == 200, r_reopen.text
            reopened = r_reopen.json()
            assert reopened["job"]["status"] == "restored"
            assert len(reopened["sample"]["blocks"]) == len(edited_blocks)

            # 6. Verify manually added block on page 2 retains page_no=2 without drawing a 0x0 bbox
            blocks_p2 = edited_blocks + [
                {
                    "self_ref": None,
                    "merged_refs": [],
                    "page_no": 2,
                    "label": "text",
                    "text": "Page 2 manually added remark.",
                    "level": 1,
                    "enumerated": False,
                }
            ]
            upd_p2 = client.post(
                f"/api/jobs/{reopened['job']['job_id']}/apply-blocks",
                json={"blocks": blocks_p2},
            ).json()
            assert "Page 2 manually added remark." in upd_p2["outputs"]["accessible_html_by_page"].get("2", "")
            assert all(
                el["bbox"]["x1"] > el["bbox"]["x0"] and el["bbox"]["y1"] > el["bbox"]["y0"]
                for el in upd_p2["elements"]
            )

            # 7. Verify prepare_dataset handles empty / missing dataset_dir cleanly
            from training.prepare_dataset import build_training_dataset

            empty_summary = build_training_dataset(
                dataset_dir=tmp_path / "nonexistent_ds",
                out_dir=tmp_path / "empty_run",
            )
            assert empty_summary["train_rows"] == 0
            assert (tmp_path / "empty_run" / "train.jsonl").read_text(encoding="utf-8") == ""
        finally:
            app_module.service = orig_service
            app_module.dataset_store = orig_store


def test_sanitize_doclang_xml_repairs_latex_and_unclosed_tags() -> None:
    """Confirm unescaped LaTeX (&, <, >) and truncated DocLang deserialize cleanly."""
    from docling_core.transforms.deserializer.doclang import DocLangDocDeserializer

    broken = (
        '<doclang>'
        '<heading level="2"><location value="10"/><location value="10"/>'
        '<location value="200"/><location value="30"/>Rank & Null Space</heading>'
        '<text><location value="10"/><location value="40"/><location value="400"/><location value="80"/>'
        'For <formula>0 < x < L</formula> and matrix '
        '<formula>B=\\begin{bmatrix}2&1\\\\4&2\\end{bmatrix}</formula></text>'
        '</doclang>'
    )
    repaired = sanitize_doclang_xml(broken)
    assert repaired is not None
    doc = DocLangDocDeserializer().deserialize_str(repaired)
    md = doc.export_to_markdown()
    assert "Rank" in md and "bmatrix" in md and "0 < x < L" in md

    # Also test unclosed </doclang> recovery
    truncated = '<doclang><text><location value="10"/><location value="10"/><location value="200"/><location value="30"/>a & b'
    repaired_trunc = sanitize_doclang_xml(truncated)
    assert repaired_trunc is not None and repaired_trunc.endswith("</doclang>")
    doc2 = DocLangDocDeserializer().deserialize_str(repaired_trunc)
    assert "a & b" in doc2.export_to_markdown(escape_html=False)


def test_inline_formulas_stay_inline_in_exports() -> None:
    """Prose with inline <formula> renders as one paragraph, not separate display blocks."""
    from docling_core.transforms.deserializer.doclang import DocLangDocDeserializer

    from backend.dataset import extract_editable_blocks
    from backend.exporters import build_accessible_html_body, export_to_latex

    source = (
        '<doclang><text><location value="10"/><location value="40"/>'
        '<location value="400"/><location value="80"/>'
        'Suppose <formula>f</formula> is continuous on <formula>[a,b]</formula> . Then:</text>'
        '<formula><location value="10"/><location value="90"/><location value="400"/>'
        '<location value="120"/>F(x)=x^2</formula></doclang>'
    )
    doc = DocLangDocDeserializer().deserialize_str(source)

    body, per_page = build_accessible_html_body(doc, {})
    paragraphs = [line for line in body.splitlines() if line.startswith("<p ")]
    assert len(paragraphs) == 1, body
    assert "Suppose \\(f\\) is continuous on \\([a,b]\\). Then:</p>" in paragraphs[0], body
    assert body.count('class="doc-formula"') == 1, body
    assert per_page[1] == body

    tex = export_to_latex(doc, "t")
    assert "Suppose $f$ is continuous on $[a,b]$. Then:" in tex

    blocks = extract_editable_blocks(doc.export_to_dict())
    assert [b["label"] for b in blocks] == ["text", "formula"], blocks
    assert blocks[0]["text"] == "Suppose $f$ is continuous on $[a,b]$. Then:"
    assert len(blocks[0]["merged_refs"]) > 1


def test_wcag_audit_remediation_and_figure_enrichment() -> None:
    """Verify WCAG 2.2 AA auditor, auto-remediation, context-grounded figure alt/desc, and chart tables."""
    from docling_core.types.doc import DoclingDocument, TableCell, TableData
    from docling_core.types.doc.document import (
        DescriptionMetaField,
        PictureClassificationMetaField,
        PictureClassificationPrediction,
        PictureMeta,
        SummaryMetaField,
        TabularChartMetaField,
    )
    from docling_core.types.doc.labels import DocItemLabel

    from backend.accessibility import (
        audit_wcag_compliance,
        auto_remediate_wcag,
        has_raw_latex_in_alt,
        latex_to_spoken_plain_text,
    )
    from backend.exporters import build_accessible_html_body, wrap_standalone_accessible_html

    # Plain-text alt sanitizer strips clichéd prefixes and LaTeX syntax
    spoken = latex_to_spoken_plain_text(r"Image of curve $y = \frac{1}{2}\sqrt{x^2 + 1}$ as $x \to \infty$")
    assert not spoken.lower().startswith("image of"), spoken
    assert not has_raw_latex_in_alt(spoken), spoken
    assert "sqrt(x^2 + 1)" in spoken and "infinity" in spoken, spoken

    doc = DoclingDocument(name="wcag_test")
    doc.add_heading(text="Linear Systems ζ Saddle Phase Portrait", level=1)
    # Skipped heading level: level=1 -> h2, level=4 -> h5 (skips h3, h4)
    doc.add_heading(text="Worked Substitution Integral", level=4)
    doc.add_text(label=DocItemLabel.FORMULA, text=r"I = \frac{7}{3\sqrt{3}")  # missing closing '}'
    pic1 = doc.add_picture()
    doc.add_text(label=DocItemLabel.TEXT, text="Other")  # hallucinated artifact beneath figure
    doc.add_text(label=DocItemLabel.TEXT, text=r"Figure 1: Shaded area under $y=x\sqrt{1+x^2}$ on $[0,\sqrt{3}]$.")

    # Second figure: computer bar chart with extracted TableData
    pic2 = doc.add_picture()
    pic2.meta = PictureMeta(
        summary=SummaryMetaField(text="Bar chart of test scores across cohorts", created_by="test"),
        description=DescriptionMetaField(
            text="Vertical bar chart comparing Cohort A (88%) and Cohort B (94%) mean scores.",
            created_by="test",
        ),
        classification=PictureClassificationMetaField(
            predictions=[PictureClassificationPrediction(class_name="bar_chart", confidence=0.95)]
        ),
        tabular_chart=TabularChartMetaField(
            title="Cohort mean scores",
            chart_data=TableData(
                num_rows=2,
                num_cols=2,
                table_cells=[
                    TableCell(text="Cohort", start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=0, end_col_offset_idx=1, column_header=True),
                    TableCell(text="Score", start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=1, end_col_offset_idx=2, column_header=True),
                    TableCell(text="A", start_row_offset_idx=1, end_row_offset_idx=2, start_col_offset_idx=0, end_col_offset_idx=1, row_header=True),
                    TableCell(text="88%", start_row_offset_idx=1, end_row_offset_idx=2, start_col_offset_idx=1, end_col_offset_idx=2),
                ],
            ),
        ),
    )

    # Headerless table (violates WCAG 1.3.1 until remediated)
    doc.add_table(
        data=TableData(
            num_rows=2,
            num_cols=2,
            table_cells=[
                TableCell(text="x", start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=0, end_col_offset_idx=1, column_header=False),
                TableCell(text="f(x)", start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=1, end_col_offset_idx=2, column_header=False),
                TableCell(text="0", start_row_offset_idx=1, end_row_offset_idx=2, start_col_offset_idx=0, end_col_offset_idx=1, column_header=False),
                TableCell(text="1", start_row_offset_idx=1, end_row_offset_idx=2, start_col_offset_idx=1, end_col_offset_idx=2, column_header=False),
            ],
        )
    )

    before = audit_wcag_compliance(doc)
    assert before["status"] == "fail", before
    assert before["counts"]["errors"] >= 3, before
    assert before["counts"]["auto_fixable"] >= 5, before

    fix_res = auto_remediate_wcag(doc)
    assert fix_res["count"] >= 5, fix_res

    after = audit_wcag_compliance(doc)
    assert after["status"] == "pass" and after["score"] == 100, after

    # Check figure 1 received context-grounded plain-text alt and MathJax long description
    assert pic1.meta is not None and pic1.meta.summary is not None and pic1.meta.description is not None
    assert not has_raw_latex_in_alt(pic1.meta.summary.text), pic1.meta.summary.text
    assert "shaded area" in pic1.meta.summary.text.lower(), pic1.meta.summary.text
    assert r"\(" in pic1.meta.description.text, pic1.meta.description.text

    body, _ = build_accessible_html_body(doc, {})
    assert "Linear Systems &amp; Saddle Phase Portrait</h2>" in body, body
    assert '<h3 id="sec-2" class="doc-heading"' in body, body
    assert ">Other</p>" not in body, body
    assert "<summary>Visual description</summary>" in body, body
    assert "<summary>Accessible data table</summary>" in body, body
    assert 'scope="col"' in body, body

    standalone = wrap_standalone_accessible_html("Calculus Notes", body)
    assert 'href="#main-content" class="skip-link"' in standalone
    assert "enableAssistiveMml: true" in standalone


def test_wcag_api_routes_and_picture_ground_truth_persistence() -> None:
    """Verify /wcag-autofix, /enrich-figures, and picture alt/description Ground Truth persistence."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        orig_service = app_module.service
        orig_store = app_module.dataset_store
        try:
            app_module.service = orig_service.__class__(data_dir=tmp_path / "data")
            app_module.dataset_store = DatasetStore(
                dataset_dir=tmp_path / "dataset",
                corpus_dir=orig_store.corpus_dir,
            )
            client = TestClient(app_module.app)

            info = client.get("/api/info").json()
            assert "vision_models" in info

            sample_html = (
                b"<!DOCTYPE html><html><body>"
                b"<h1>Phase Portrait</h1><p>Trajectories approach y = x.</p>"
                b"</body></html>"
            )
            conv_res = client.post(
                "/api/convert",
                files={"file": ("notes.html", sample_html, "text/html")},
                data={"pipeline": "standard", "figure_enrichment_mode": "context", "auto_fix_wcag": "true"},
            )
            assert conv_res.status_code == 200, conv_res.text
            job = conv_res.json()
            assert "wcag_audit" in job
            job_id = job["job_id"]

            fix_resp = client.post(f"/api/jobs/{job_id}/wcag-autofix")
            assert fix_resp.status_code == 200
            assert "wcag_audit" in fix_resp.json()

            enrich_resp = client.post(
                f"/api/jobs/{job_id}/enrich-figures",
                json={"mode": "context", "vlm_model": "auto"},
            )
            assert enrich_resp.status_code == 200

            blocks = client.get(f"/api/jobs/{job_id}/blocks").json()["blocks"]
            blocks.append(
                {
                    "self_ref": None,
                    "merged_refs": [],
                    "page_no": 1,
                    "label": "picture",
                    "text": "Figure 1: Saddle trajectories.",
                    "alt_text": "Image of saddle trajectories $x_2 = x_1$",
                    "long_description": r"Saddle phase portrait with unstable line \(x_2 = x_1\) and arrows diverging from the origin.",
                    "level": 1,
                    "enumerated": False,
                }
            )
            save_resp = client.post(
                "/api/dataset/save",
                json={
                    "job_id": job_id,
                    "doc_id": "fig_gt_test",
                    "split": "train",
                    "notes": "figure a11y test",
                    "blocks": blocks,
                },
            )
            assert save_resp.status_code == 200, save_resp.text
            saved_data = save_resp.json()
            assert saved_data["wcag_audit"]["status"] == "pass", saved_data["wcag_audit"]
            assert "<summary>Visual description</summary>" in saved_data["corrected_preview_html"]
            # Clichéd prefix & raw $ stripped from alt, while MathJax preserved in long description
            corr_html = client.get("/api/dataset/fig_gt_test/download/corrected/html").text
            assert "Saddle trajectories x_2 = x_1" in corr_html
            assert "Image of saddle" not in corr_html

            # Phase 2 endpoints: job & dataset EPUB 3 + LMS HTML exports
            epub_resp = client.get(f"/api/jobs/{job_id}/export/epub")
            assert epub_resp.status_code == 200
            assert epub_resp.headers["content-type"].startswith("application/epub+zip")
            assert epub_resp.content[:2] == b"PK"

            lms_resp = client.get(f"/api/jobs/{job_id}/export/lms_html")
            assert lms_resp.status_code == 200
            assert "<script" not in lms_resp.text and "style=" in lms_resp.text

            ds_epub_resp = client.get("/api/dataset/fig_gt_test/download/corrected/epub")
            assert ds_epub_resp.status_code == 200
            assert ds_epub_resp.content[:2] == b"PK"
        finally:
            app_module.service = orig_service
            app_module.dataset_store = orig_store


def test_epub3_lms_and_accessible_reader_exports() -> None:
    """Validate OCF 3.3 EPUB structure, XML/MathML validity, Canvas LMS inline HTML, and Reader shell."""
    import xml.etree.ElementTree as ET
    import zipfile
    from io import BytesIO

    from docling_core.types.doc import DoclingDocument, ImageRef, TableCell, TableData
    from docling_core.types.doc.document import (
        DescriptionMetaField,
        PictureMeta,
        SummaryMetaField,
    )
    from docling_core.types.doc.labels import DocItemLabel
    from PIL import Image

    from backend.exporters import build_accessible_html_body, wrap_standalone_accessible_html
    from backend.publishers import export_to_epub3, export_to_lms_html

    doc = DoclingDocument(name="calculus_epub")
    doc.add_heading(text="Fundamental Theorem of Calculus", level=1)
    doc.add_text(
        label=DocItemLabel.TEXT,
        text=r"Suppose $f$ is continuous on $[a,b]$ & differentiable on $(a,b)$.",
    )
    doc.add_text(
        label=DocItemLabel.FORMULA,
        text=r"\begin{aligned} I &= \int_{a}^{b} f(x)\,dx \\ &= F(b) - F(a) \end{aligned}",
    )
    doc.add_heading(text="Substitution Example", level=2)
    pil_fig = Image.new("RGB", (120, 80), color=(248, 250, 252))
    pic = doc.add_picture(image=ImageRef.from_pil(pil_fig, dpi=72))
    pic.meta = PictureMeta(
        summary=SummaryMetaField(text="Shaded region under curve y = x*sqrt(1+x^2)", created_by="test"),
        description=DescriptionMetaField(
            text=r"Area bounded by \(y = x\sqrt{1+x^2}\) from \(x=0\) to \(x=\sqrt{3}\).",
            created_by="test",
        ),
    )
    doc.add_table(
        data=TableData(
            num_rows=2,
            num_cols=2,
            table_cells=[
                TableCell(text="x", start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=0, end_col_offset_idx=1, column_header=True),
                TableCell(text="u = 1 + x^2", start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=1, end_col_offset_idx=2, column_header=True),
                TableCell(text="0", start_row_offset_idx=1, end_row_offset_idx=2, start_col_offset_idx=0, end_col_offset_idx=1),
                TableCell(text="1", start_row_offset_idx=1, end_row_offset_idx=2, start_col_offset_idx=1, end_col_offset_idx=2),
            ],
        )
    )

    # 1. Validate EPUB 3.3 archive, OCF mimetype entry, strict XML parsing, and native MathML
    epub_bytes = export_to_epub3(doc, {}, title="FTC & Substitution")
    with zipfile.ZipFile(BytesIO(epub_bytes), "r") as zf:
        infos = zf.infolist()
        assert infos[0].filename == "mimetype", infos[0].filename
        assert infos[0].compress_type == zipfile.ZIP_STORED, infos[0].compress_type
        assert zf.read("mimetype") == b"application/epub+zip"

        names = set(zf.namelist())
        assert {
            "META-INF/container.xml",
            "EPUB/package.opf",
            "EPUB/nav.xhtml",
            "EPUB/styles/ebook.css",
            "EPUB/content.xhtml",
            "EPUB/images/fig_001.png",
        }.issubset(names), names

        for xml_member in ("META-INF/container.xml", "EPUB/package.opf", "EPUB/nav.xhtml", "EPUB/content.xhtml"):
            ET.fromstring(zf.read(xml_member))

        opf_txt = zf.read("EPUB/package.opf").decode("utf-8")
        assert 'properties="mathml"' in opf_txt
        assert "schema:accessibilityFeature" in opf_txt and ">MathML<" in opf_txt

        content_txt = zf.read("EPUB/content.xhtml").decode("utf-8")
        assert 'xmlns="http://www.w3.org/1998/Math/MathML"' in content_txt
        assert 'alttext="' in content_txt
        assert 'src="images/fig_001.png"' in content_txt
        assert '<details class="fig-details"><summary>Visual description</summary>' in content_txt

        nav_txt = zf.read("EPUB/nav.xhtml").decode("utf-8")
        assert 'href="content.xhtml#sec-1"' in nav_txt
        assert 'href="content.xhtml#sec-2"' in nav_txt

    # 2. Validate Canvas / LMS snippet (inline styles, no <head>/<script>/class/data-ref)
    lms = export_to_lms_html(doc, {}, title="FTC & Substitution")
    assert "<!DOCTYPE" not in lms and "<script" not in lms and "<style" not in lms
    assert "class=" not in lms and "data-ref=" not in lms
    assert 'style="max-width:52rem;' in lms
    assert r"\(f\)" in lms and r"\[\begin{aligned}" in lms
    assert 'scope="col"' in lms

    # 3. Validate Standalone WCAG 2.2 AA Reader shell (TOC + Reader Preferences toolbar)
    body, _ = build_accessible_html_body(doc, {}, embed_figure_data_uris=True)
    reader = wrap_standalone_accessible_html("FTC & Substitution", body)
    assert 'class="reader-toolbar" aria-label="Reader preferences"' in reader
    assert 'class="doc-toc" aria-label="Table of contents"' in reader
    assert 'href="#sec-1"' in reader and 'href="#sec-2"' in reader
    assert 'id="rd-expand-figs"' in reader


def test_hybrid_crop_specialist_detection_cropping_and_routes() -> None:
    """Verify suspicious 500M block flagging, bbox cropping, inline-group replacement, and API routes."""
    from unittest.mock import patch

    from docling_core.transforms.deserializer.doclang import DocLangDocDeserializer
    from docling_core.types.doc import DoclingDocument, Size
    from PIL import Image

    from backend import crop_specialist
    from backend.crop_specialist import (
        crop_refs_from_page,
        detect_suspicious_blocks,
        refine_document_crops,
    )

    # Guard against regression on the Open file button focus-flash bug
    index_html = (Path(__file__).resolve().parent.parent / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'id="open-file-btn"' in index_html
    assert 'for="file-input"' not in index_html

    doclang = (
        "<doclang>"
        '<heading level="2"><location value="50"/><location value="30"/><location value="600"/><location value="70"/>'
        "2. Ergensectors, General Solution \\xi IVP</heading>"
        '<text><location value="50"/><location value="90"/><location value="700"/><location value="140"/>'
        "Evaluate <formula>I=\\int_{0}^{\\sqrt{3}}x\\int_{1}^{x^{2}}dx</formula> on <formula>[0,\\sqrt{3}]</formula>.</text>"
        '<formula><location value="50"/><location value="160"/><location value="700"/><location value="240"/>'
        "A=\\begin{bmatrix}1/2&amp;3/2\\\\3/2&amp;1/2\\end{bmatrix}</formula>"
        '<text><location value="50"/><location value="260"/><location value="700"/><location value="300"/>'
        "Clean plain paragraph with no issues.</text>"
        "</doclang>"
    )
    doc = DocLangDocDeserializer().deserialize_str(doclang)
    doc.add_page(page_no=1, size=Size(width=1000.0, height=1000.0))

    flagged = detect_suspicious_blocks(doc)
    assert len(flagged) == 3, flagged
    flagged_labels = [f["label"] for f in flagged]
    assert flagged_labels == ["section_header", "text", "formula"], flagged_labels

    with tempfile.TemporaryDirectory() as tmp:
        pages_dir = Path(tmp) / "pages"
        pages_dir.mkdir(parents=True)
        Image.new("RGB", (1200, 1600), color=(255, 255, 255)).save(pages_dir / "page_001.png", format="PNG")

        # Union crop across inline child refs resolves parent's prov cleanly
        cropped = crop_refs_from_page(doc, [flagged[1]["self_ref"]], pages_dir)
        assert cropped is not None
        crop_im, pno, _ = cropped
        assert pno == 1 and crop_im.width > 50 and crop_im.height >= 72

        fake_replies = {
            "section_header": "2. Eigenvectors, General Solution & IVP",
            "text": r"Evaluate $I = \int_{0}^{\sqrt{3}} x\sqrt{1+x^2}\,dx$ on $[0,\sqrt{3}]$.",
            "formula": r"A = \begin{bmatrix} 1/2 & 3/2 \\ 3/2 & 1/2 \end{bmatrix}",
        }
        with (
            patch.object(crop_specialist, "pick_best_crop_vlm", return_value="qwen3-vl:4b-instruct-q4_K_M"),
            patch.object(
                crop_specialist,
                "transcribe_crop_with_ollama",
                side_effect=lambda img, *, label, **kw: (fake_replies[label], "qwen3-vl:4b-instruct-q4_K_M"),
            ),
        ):
            summary = refine_document_crops(doc, pages_dir=pages_dir, model="auto")
            assert summary["flagged_count"] == 3
            assert summary["refined_count"] == 3, summary

        # Confirm mutated DoclingDocument validates cleanly and collapsed old inline group
        validated = DoclingDocument.model_validate(doc.export_to_dict())
        md = validated.export_to_markdown(escape_html=False)
        assert "Eigenvectors, General Solution & IVP" in md, md
        assert r"x\sqrt{1+x^2}" in md, md

        # Verify /api/show capability discovery (glm-ocr, gemma4, non-vision, embed) & GLM-OCR task prefixes
        import io as _io
        import json as _json_mod
        from backend import accessibility as a11y_mod
        from backend.rag_store import detect_local_rag_models

        a11y_mod._OLLAMA_SHOW_CACHE.clear()
        captured_chat_bodies: list[dict[str, object]] = []

        class _FakeJsonResp:
            def __init__(self, obj: dict[str, object]) -> None:
                self._buf = _io.BytesIO(_json_mod.dumps(obj).encode("utf-8"))

            def read(self) -> bytes:
                return self._buf.read()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        fake_tags = {
            "models": [
                {"name": "glm-ocr:latest", "digest": "d1", "size": 1_000_000_000, "details": {"family": "glmocr"}},
                {"name": "maternion/LightOnOCR-3:0.8b", "digest": "d6", "size": 1_100_000_000, "details": {"family": "qwen35"}},
                {"name": "gemma4:e2b", "digest": "d2", "size": 2_400_000_000, "details": {"family": "gemma4"}},
                {"name": "llama3.2:1b", "digest": "d3", "size": 1_200_000_000, "details": {"family": "llama"}},
                {"name": "custom-embed:v1", "digest": "d4", "size": 300_000_000, "details": {"family": "bert"}},
                {
                    "name": "hf.co/ibm-granite/granite-vision-5.0-4b-GGUF:Q4_K_M",
                    "digest": "d5",
                    "size": 2_099_508_800,
                    "details": {"family": "granite"},
                },
            ]
        }
        fake_shows = {
            "glm-ocr:latest": {"capabilities": ["completion", "vision"]},
            "maternion/LightOnOCR-3:0.8b": {"capabilities": ["completion", "vision", "thinking"]},
            "gemma4:e2b": {"capabilities": ["completion", "vision"]},
            "llama3.2:1b": {"capabilities": ["completion"]},
            "custom-embed:v1": {"capabilities": ["embedding"]},
            "qwen3.5:0.8b-mlx": {"capabilities": ["completion", "vision", "thinking"]},
        }
        corrupt_mmproj_err = _json_mod.dumps(
            {
                "error": 'read mmproj metadata "/blobs/sha256-504d": read GGUF metadata "/blobs/sha256-504d": unsupported file type [123 34 109 101]'
            }
        ).encode("utf-8")

        def _fake_ollama_open(req, timeout=None):
            import urllib.error as _urlerr

            url = req.full_url
            if url.endswith("/api/tags"):
                return _FakeJsonResp(fake_tags)
            if url.endswith("/api/show"):
                mname = _json_mod.loads(req.data.decode("utf-8"))["model"]
                if "granite-vision-5.0" in mname:
                    raise _urlerr.HTTPError(url, 500, "Internal Server Error", {}, _io.BytesIO(corrupt_mmproj_err))
                return _FakeJsonResp(fake_shows.get(mname, {}))
            body_dict = _json_mod.loads(req.data.decode("utf-8"))
            captured_chat_bodies.append(body_dict)
            if "granite-vision-5.0" in str(body_dict.get("model")):
                raise _urlerr.HTTPError(url, 500, "Internal Server Error", {}, _io.BytesIO(corrupt_mmproj_err))
            if "glm-ocr" in str(body_dict.get("model")):
                return _FakeJsonResp({"message": {"content": "Formula Recognition: x^2 + y^2 = r^2"}})
            if "lightonocr" in str(body_dict.get("model")).lower():
                return _FakeJsonResp({"message": {"content": "$$\\frac{dy}{dx} + 2y = e^{-x}$$"}})
            return _FakeJsonResp({"message": {"content": "<think>ignore</think>\\int_0^1 x\\,dx ="}})

        with patch.object(crop_specialist._LOCAL_OPENER, "open", side_effect=_fake_ollama_open):
            vms = a11y_mod.detect_local_vision_models()
            vm_ids = [m["id"] for m in vms]
            assert "glm-ocr:latest" in vm_ids and "gemma4:e2b" in vm_ids, vm_ids
            assert "maternion/LightOnOCR-3:0.8b" in vm_ids, vm_ids
            assert "llama3.2:1b" not in vm_ids and "custom-embed:v1" not in vm_ids, vm_ids
            assert "hf.co/ibm-granite/granite-vision-5.0-4b-GGUF:Q4_K_M" not in vm_ids, vm_ids
            glm_entry = next(m for m in vms if m["id"] == "glm-ocr:latest")
            assert glm_entry["is_ocr_specialist"] is True
            lighton_entry = next(m for m in vms if m["id"] == "maternion/LightOnOCR-3:0.8b")
            assert lighton_entry["is_ocr_specialist"] is True

            broken_ms = a11y_mod.detect_broken_ollama_models()
            assert len(broken_ms) == 1
            assert broken_ms[0]["id"] == "hf.co/ibm-granite/granite-vision-5.0-4b-GGUF:Q4_K_M"
            assert "mmproj" in broken_ms[0]["error"] and "Modelfile" in broken_ms[0]["error"]

            rag_m = detect_local_rag_models()
            chat_ids = [m["id"] for m in rag_m["chat_models"]]
            emb_ids = [m["id"] for m in rag_m["embed_models"]]
            assert "gemma4:e2b" in chat_ids and "llama3.2:1b" in chat_ids, chat_ids
            assert "glm-ocr:latest" not in chat_ids, chat_ids
            assert "maternion/LightOnOCR-3:0.8b" not in chat_ids, chat_ids
            assert "hf.co/ibm-granite/granite-vision-5.0-4b-GGUF:Q4_K_M" not in chat_ids, chat_ids
            assert "custom-embed:v1" in emb_ids, emb_ids

            # 3) Corrupt model with raise_on_error=True surfaces actionable HTTP 500 mmproj diagnostic
            try:
                crop_specialist.transcribe_crop_with_ollama(
                    crop_im,
                    label="formula",
                    model="hf.co/ibm-granite/granite-vision-5.0-4b-GGUF:Q4_K_M",
                    raise_on_error=True,
                )
                raise AssertionError("Expected RuntimeError for corrupt mmproj HTTP 500")
            except RuntimeError as exc_err:
                assert "HTTP 500" in str(exc_err) and "mmproj" in str(exc_err), str(exc_err)

            # 1) Thinking VLM (qwen3.5): includes think=False + verbatim non-solving system prompt
            out_tex, used_m = crop_specialist.transcribe_crop_with_ollama(
                crop_im, label="formula", model="qwen3.5:0.8b-mlx"
            )
            assert out_tex == r"\int_0^1 x\,dx =", out_tex
            assert used_m == "qwen3.5:0.8b-mlx"
            qwen_body = captured_chat_bodies[-1]
            assert qwen_body.get("think") is False
            assert qwen_body["messages"][0]["role"] == "system"
            assert "Do NOT reason, explain, solve" in qwen_body["messages"][0]["content"]

            # 2) Pure OCR decoder (glm-ocr): sends bare "Formula Recognition:", no system msg, no 'think' key
            glm_tex, glm_used = crop_specialist.transcribe_crop_with_ollama(
                crop_im, label="formula", model="glm-ocr:latest"
            )
            assert glm_tex == "x^2 + y^2 = r^2", glm_tex
            assert glm_used == "glm-ocr:latest"
            glm_body = captured_chat_bodies[-1]
            assert "think" not in glm_body, glm_body
            assert len(glm_body["messages"]) == 1
            assert glm_body["messages"][0]["role"] == "user"
            assert glm_body["messages"][0]["content"] == "Formula Recognition:"
            assert glm_body["options"]["repeat_penalty"] == 1.12

            # 4) LightOnOCR-3 pure OCR decoder: sends empty user prompt "", think=False, and unwraps $$...$$
            lo_tex, lo_used = crop_specialist.transcribe_crop_with_ollama(
                crop_im, label="formula", model="maternion/LightOnOCR-3:0.8b"
            )
            assert lo_tex == r"\frac{dy}{dx} + 2y = e^{-x}", lo_tex
            assert lo_used == "maternion/LightOnOCR-3:0.8b"
            lo_body = captured_chat_bodies[-1]
            assert lo_body.get("think") is False
            assert len(lo_body["messages"]) == 1
            assert lo_body["messages"][0]["role"] == "user"
            assert lo_body["messages"][0]["content"] == ""
        a11y_mod._OLLAMA_SHOW_CACHE.clear()

        # Also test FastAPI /reread-crop and /hybrid-refine routes end-to-end
        orig_service = app_module.service
        try:
            app_module.service = orig_service.__class__(data_dir=Path(tmp) / "svc_data")
            client = TestClient(app_module.app)
            conv_job = client.post(
                "/api/convert",
                files={"file": ("crop_route.html", b"<h1>Matrix Check</h1><p>Test line</p>", "text/html")},
                data={"pipeline": "standard"},
            ).json()
            jid = conv_job["job_id"]
            jdir = app_module.service._safe_job_dir(jid)
            assert jdir is not None
            # Inject synthetic page image + bbox provenance so /reread-crop crops a real PNG
            from docling_core.types.doc import BoundingBox
            from docling_core.types.doc.common.reference import ProvenanceItem

            (jdir / "pages").mkdir(exist_ok=True)
            Image.new("RGB", (800, 1000), color=(255, 255, 255)).save(jdir / "pages" / "page_001.png", format="PNG")
            stored = app_module.service.get_job(jid)
            assert stored is not None
            doc_obj = DoclingDocument.model_validate(stored["outputs"]["json"])
            doc_obj.add_page(page_no=1, size=Size(width=800.0, height=1000.0))
            first_ref = doc_obj.texts[0].self_ref
            doc_obj.texts[0].prov = [
                ProvenanceItem(page_no=1, bbox=BoundingBox(l=20, t=20, r=400, b=80), charspan=(0, 10))
            ]
            stored["outputs"]["json"] = doc_obj.export_to_dict()
            import json as _json

            (jdir / "result.json").write_text(_json.dumps(stored), encoding="utf-8")

            from backend import converter as conv_module

            with patch.object(
                conv_module,
                "transcribe_crop_with_ollama",
                return_value=("Verified Crop Text", "qwen3.5:0.8b-mlx"),
            ):
                rr = client.post(
                    f"/api/jobs/{jid}/reread-crop",
                    json={"refs": [first_ref], "label": "text", "model": "auto"},
                )
            assert rr.status_code == 200, rr.text
            rr_body = rr.json()
            assert rr_body["text"] == "Verified Crop Text"
            assert rr_body["model_used"] == "qwen3.5:0.8b-mlx"
            assert rr_body["crop_data_uri"].startswith("data:image/png;base64,")

            # Verify /reread-crop surfaces real RuntimeError details as HTTP 503
            with patch.object(
                conv_module,
                "transcribe_crop_with_ollama",
                side_effect=RuntimeError("Ollama model 'broken:tag' failed (HTTP 500): invalid mmproj"),
            ):
                rr_fail = client.post(
                    f"/api/jobs/{jid}/reread-crop",
                    json={"refs": [first_ref], "label": "text", "model": "broken:tag"},
                )
            assert rr_fail.status_code == 503
            assert "invalid mmproj" in rr_fail.json()["detail"]
        finally:
            app_module.service = orig_service


def test_apply_blocks_syncs_views_and_exports_while_preserving_raw_baseline() -> None:
    """Confirm Ground Truth Editor changes propagate to all tabs & Export files without overwriting raw baseline."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        orig_service = app_module.service
        orig_store = app_module.dataset_store
        try:
            app_module.service = orig_service.__class__(data_dir=tmp_path / "data")
            app_module.dataset_store = DatasetStore(
                dataset_dir=tmp_path / "dataset",
                corpus_dir=orig_store.corpus_dir,
            )
            client = TestClient(app_module.app)

            raw_html = (
                b"<!DOCTYPE html><html><body>"
                b"<h1>Constable Manifold</h1><p>Initial raw text with typo.</p>"
                b"</body></html>"
            )
            conv = client.post(
                "/api/convert",
                files={"file": ("lecture.html", raw_html, "text/html")},
                data={"pipeline": "standard"},
            ).json()
            job_id = conv["job_id"]

            blocks_payload = client.get(f"/api/jobs/{job_id}/blocks").json()
            blocks = blocks_payload["blocks"]
            assert any("Constable" in b["text"] for b in blocks), blocks
            for b in blocks:
                b["text"] = b["text"].replace("Constable", "Unstable").replace("typo", "verified math $x^2$")

            # Apply edits to live job views & exports
            applied = client.post(
                f"/api/jobs/{job_id}/apply-blocks",
                json={"blocks": blocks},
            )
            assert applied.status_code == 200, applied.text
            updated_job = applied.json()
            assert "Unstable Manifold" in updated_job["outputs"]["accessible_html"]
            assert "Unstable Manifold" in updated_job["outputs"]["markdown"]
            assert "Unstable Manifold" in updated_job["outputs"]["latex"]
            assert "Constable" not in updated_job["outputs"]["markdown"]

            # Topbar Export endpoints reflect the edited blocks
            exp_html = client.get(f"/api/jobs/{job_id}/export/html").text
            exp_lms = client.get(f"/api/jobs/{job_id}/export/lms_html").text
            exp_md = client.get(f"/api/jobs/{job_id}/export/md").text
            assert "Unstable Manifold" in exp_html
            assert "Unstable Manifold" in exp_lms
            assert "Unstable Manifold" in exp_md

            # Saving Ground Truth STILL compares against untouched raw baseline ("Constable")
            save_res = client.post(
                "/api/dataset/save",
                json={
                    "job_id": job_id,
                    "doc_id": "sync_test",
                    "split": "train",
                    "notes": "",
                    "blocks": blocks,
                },
            ).json()
            assert save_res["meta"]["metrics"]["blocks_changed"] >= 1
            assert save_res["meta"]["metrics"]["markdown_similarity"] < 1.0
            raw_saved_md = client.get("/api/dataset/sync_test/download/raw/md").text
            corr_saved_md = client.get("/api/dataset/sync_test/download/corrected/md").text
            assert "Constable" in raw_saved_md
            assert "Unstable" in corr_saved_md

            # Reset to raw restores original views & exports
            reset_res = client.post(
                f"/api/jobs/{job_id}/apply-blocks",
                json={"blocks": [], "reset_to_raw": True},
            ).json()
            assert "Constable Manifold" in reset_res["outputs"]["markdown"]
        finally:
            app_module.service = orig_service
            app_module.dataset_store = orig_store


def test_course_rag_indexing_hybrid_search_and_cited_qa() -> None:
    """Verify Course CRUD, opt-in AST+figure indexing, auto-reindex on edits, hybrid search, and cited Q&A."""
    import io
    import json as _json
    from unittest.mock import patch

    from backend import rag_store as rag_module
    from backend.rag_store import CourseRagStore

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        orig_service = app_module.service
        orig_rag = app_module.rag_store
        try:
            app_module.service = orig_service.__class__(data_dir=tmp_path / "data")
            app_module.rag_store = CourseRagStore(db_path=tmp_path / "data" / "library.sqlite")
            client = TestClient(app_module.app)

            info = client.get("/api/info").json()
            assert "rag_models" in info

            # 1. Create a course collection
            c_res = client.post(
                "/api/courses",
                json={"name": "Differential Equations", "code": "MATH 240"},
            )
            assert c_res.status_code == 200, c_res.text
            course = c_res.json()
            course_id = course["course_id"]

            # 2. Convert two STEM lecture notes (opt-in: not in course until added)
            lec1_html = (
                b"<!DOCTYPE html><html><body>"
                b"<h1>Lecture 1: Saddle Equilibrium</h1>"
                b"<p>For eigenvalues \\lambda_1 = 2 and \\lambda_2 = -1, the origin is a saddle point "
                b"with unstable manifold y = x.</p>"
                b"</body></html>"
            )
            lec2_html = (
                b"<!DOCTYPE html><html><body>"
                b"<h1>Lecture 2: Laplace Transform Table</h1>"
                b"<p>The Laplace transform converts linear ODEs into algebraic equations in s.</p>"
                b"<table><thead><tr><th>f(t)</th><th>F(s)</th></tr></thead>"
                b"<tbody><tr><td>e^{at}</td><td>1 / (s - a)</td></tr></tbody></table>"
                b"</body></html>"
            )
            job1 = client.post(
                "/api/convert",
                files={"file": ("lec01_saddle.html", lec1_html, "text/html")},
                data={"pipeline": "standard"},
            ).json()
            job2 = client.post(
                "/api/convert",
                files={"file": ("lec02_laplace.html", lec2_html, "text/html")},
                data={"pipeline": "standard"},
            ).json()
            assert job1["courses"] == []

            # 3. Opt-in index both lectures into MATH 240
            idx1 = client.post(
                f"/api/courses/{course_id}/documents",
                json={"job_id": job1["job_id"], "title": "Lecture 1 — Saddle Systems", "use_embeddings": False},
            )
            assert idx1.status_code == 200, idx1.text
            assert idx1.json()["indexed"]["chunk_count"] >= 1
            assert len(idx1.json()["job_courses"]) == 1

            idx2 = client.post(
                f"/api/courses/{course_id}/documents",
                json={"job_id": job2["job_id"], "title": "Lecture 2 — Laplace Transforms", "use_embeddings": False},
            )
            assert idx2.status_code == 200, idx2.text
            assert idx2.json()["course"]["doc_count"] == 2

            # 4. Hybrid FTS5 + math token search ranks Laplace table for '1 / (s - a)'
            s_res = client.post(
                f"/api/courses/{course_id}/search",
                json={"query": "Laplace transform e^{at} 1 / (s - a)", "top_k": 4},
            )
            assert s_res.status_code == 200
            hits = s_res.json()["results"]
            assert hits and hits[0]["job_id"] == job2["job_id"], hits

            # 5. Ground Truth Editor edit on Lecture 1 auto-reindexes Course Hub immediately
            blocks1 = client.get(f"/api/jobs/{job1['job_id']}/blocks").json()["blocks"]
            for b in blocks1:
                b["text"] = b["text"].replace("unstable manifold y = x", "spiraling Poincaré separatrix y = 3x")
            upd = client.post(
                f"/api/jobs/{job1['job_id']}/apply-blocks",
                json={"blocks": blocks1},
            )
            assert upd.status_code == 200
            assert len(upd.json()["courses"]) == 1

            s_updated = client.post(
                f"/api/courses/{course_id}/search",
                json={"query": "Poincaré separatrix", "top_k": 3},
            ).json()["results"]
            assert s_updated and "separatrix" in s_updated[0]["content"], s_updated

            # 6. Cited Q&A formats inline [1] citation pills & preserves LaTeX subscripts for MathJax
            fake_ollama_resp = _json.dumps(
                {
                    "message": {
                        "content": (
                            "From the phase-plane lecture [1], the separatrix is $y_1 = 3x_1$, "
                            "and the exponential transform satisfies:\n\n"
                            "$$F_1(s) = \\frac{1}{s - a}$$ [2]"
                        )
                    }
                }
            ).encode("utf-8")

            class _FakeHttpResp:
                def __enter__(self):
                    return io.BytesIO(fake_ollama_resp)

                def __exit__(self, *args):
                    return False

            with (
                patch.object(
                    rag_module,
                    "detect_local_rag_models",
                    return_value={"chat_models": [{"id": "qwen3.5:4b-mlx", "name": "qwen3.5:4b-mlx", "size_gb": 3.7}], "embed_models": []},
                ),
                patch.object(rag_module._LOCAL_OPENER, "open", return_value=_FakeHttpResp()),
            ):
                qa_res = client.post(
                    f"/api/courses/{course_id}/ask",
                    json={"question": "What is the separatrix and Laplace transform?", "model": "auto"},
                )
            assert qa_res.status_code == 200, qa_res.text
            qa = qa_res.json()
            assert qa["model_used"] == "qwen3.5:4b-mlx"
            assert 'class="cite-pill"' in qa["answer_html"], qa["answer_html"]
            assert 'data-cite="1"' in qa["answer_html"]
            # Subscripts y_1 and x_1 must NOT be mangled into <em> tags by Markdown
            assert r"\(y_1 = 3x_1\)" in qa["answer_html"], qa["answer_html"]
            assert r"\frac{1}{s - a}" in qa["answer_html"], qa["answer_html"]

            # 7. Removing a document and deleting the course clean up cleanly
            rm_res = client.delete(f"/api/courses/{course_id}/documents/{job2['job_id']}")
            assert rm_res.status_code == 200
            assert rm_res.json()["course"]["doc_count"] == 1

            del_res = client.delete(f"/api/courses/{course_id}")
            assert del_res.status_code == 200
            assert client.get(f"/api/courses/{course_id}").status_code == 404
        finally:
            app_module.service = orig_service
            app_module.rag_store = orig_rag


def test_study_generators_all_exports_and_mcp_server() -> None:
    """Verify STEM study generators, collapsible solutions, HTML/EPUB/LMS/MD/LaTeX exports, and MCP stdio server."""
    import io
    import json as _json
    import xml.etree.ElementTree as ET
    import zipfile
    from unittest.mock import patch

    from backend import rag_store as rag_module
    from backend import study_generator as study_module
    from backend.mcp_server import McpCourseServer
    from backend.rag_store import CourseRagStore

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        data_dir = tmp_path / "data"
        orig_service = app_module.service
        orig_rag = app_module.rag_store
        try:
            app_module.service = orig_service.__class__(data_dir=data_dir)
            app_module.rag_store = CourseRagStore(db_path=data_dir / "library.sqlite")
            client = TestClient(app_module.app)

            info = client.get("/api/info").json()
            assert "mcp_server" in info and info["mcp_server"]["args"]
            assert client.get("/help").status_code == 200

            course = client.post(
                "/api/courses",
                json={"name": "Calculus II", "code": "MATH 152"},
            ).json()
            course_id = course["course_id"]

            notes_html = (
                b"<!DOCTYPE html><html><body>"
                b"<h1>Integration by Parts & Improper Integrals</h1>"
                b"<p>For differentiable u(x) and v(x), \\int u\\,dv = uv - \\int v\\,du.</p>"
                b"<p>The p-integral \\int_1^\\infty x^{-p}\\,dx converges iff p > 1.</p>"
                b"</body></html>"
            )
            job = client.post(
                "/api/convert",
                files={"file": ("calc2_ibp.html", notes_html, "text/html")},
                data={"pipeline": "standard"},
            ).json()
            client.post(
                f"/api/courses/{course_id}/documents",
                json={"job_id": job["job_id"], "title": "Lecture 3 — Integration by Parts", "use_embeddings": False},
            )

            fake_study_reply = _json.dumps(
                {
                    "message": {
                        "content": (
                            "## Practice Set: Integration Techniques\n\n"
                            "### Problem 1 (Warm-Up)\n"
                            "Evaluate $\\int x e^x\\,dx$ using integration by parts [1].\n\n"
                            ":::solution[Worked Solution]\n"
                            "Let $u_1 = x$ and $dv_1 = e^x\\,dx$, so $du_1 = dx$ and $v_1 = e^x$:\n"
                            "\\[ \\int x e^x\\,dx = x e^x - e^x + C \\]\n"
                            ":::\n\n"
                            "### Problem 2 (Convergence)\n"
                            "Determine whether $\\int_1^\\infty x^{-3}\\,dx$ converges [1].\n\n"
                            ":::solution[Worked Solution]\n"
                            "Since $p = 3 > 1$, the improper $p$-integral converges to $\\frac{1}{3 - 1} = \\frac{1}{2}$.\n"
                            ":::"
                        )
                    }
                }
            ).encode("utf-8")

            class _FakeStudyResp:
                def __enter__(self):
                    return io.BytesIO(fake_study_reply)

                def __exit__(self, *args):
                    return False

            with (
                patch.object(
                    study_module,
                    "detect_local_rag_models",
                    return_value={"chat_models": [{"id": "qwen3.5:4b-mlx", "name": "qwen3.5:4b-mlx", "size_gb": 3.7}], "embed_models": []},
                ),
                patch.object(rag_module._LOCAL_OPENER, "open", return_value=_FakeStudyResp()),
            ):
                gen_res = client.post(
                    f"/api/courses/{course_id}/study-guides",
                    json={"kind": "practice_problems", "topic_focus": "integration", "problem_count": 2},
                )
            assert gen_res.status_code == 200, gen_res.text
            art = gen_res.json()
            art_id = art["artifact_id"]
            assert art["kind"] == "practice_problems"
            # Verify accessible <details> solution disclosures (no headings inside <summary>) + cite pills + math
            assert art["rendered_html"].count('class="study-solution-details"') == 2, art["rendered_html"]
            assert "<summary>Worked Solution</summary>" in art["rendered_html"]
            assert 'class="cite-pill"' in art["rendered_html"]
            assert r"\(u_1 = x\)" in art["rendered_html"]

            # Verify all 5 multi-format exports on the study guide
            r_html = client.get(f"/api/courses/{course_id}/study-guides/{art_id}/export/html")
            assert r_html.status_code == 200
            assert "Expand all solutions" in r_html.text
            assert "Referenced Course Notes" in r_html.text

            r_epub = client.get(f"/api/courses/{course_id}/study-guides/{art_id}/export/epub")
            assert r_epub.status_code == 200
            with zipfile.ZipFile(io.BytesIO(r_epub.content), "r") as zf:
                assert zf.infolist()[0].filename == "mimetype"
                assert zf.read("mimetype") == b"application/epub+zip"
                for xml_name in ("META-INF/container.xml", "EPUB/package.opf", "EPUB/nav.xhtml", "EPUB/content.xhtml"):
                    ET.fromstring(zf.read(xml_name))
                epub_content = zf.read("EPUB/content.xhtml").decode("utf-8")
                assert 'xmlns="http://www.w3.org/1998/Math/MathML"' in epub_content
                assert "<summary>Worked Solution</summary>" in epub_content

            r_lms = client.get(f"/api/courses/{course_id}/study-guides/{art_id}/export/lms_html")
            assert r_lms.status_code == 200
            assert "<script" not in r_lms.text and "class=" not in r_lms.text
            assert "<details" in r_lms.text and "Worked Solution" in r_lms.text

            r_md = client.get(f"/api/courses/{course_id}/study-guides/{art_id}/export/md")
            assert r_md.status_code == 200
            assert "<details>" in r_md.text and "<summary>Worked Solution</summary>" in r_md.text

            r_tex = client.get(f"/api/courses/{course_id}/study-guides/{art_id}/export/tex")
            assert r_tex.status_code == 200
            assert r"\documentclass[11pt]{article}" in r_tex.text
            assert r"\subsection*{Worked Solution}" in r_tex.text

            # Verify local MCP server JSON-RPC 2.0 handlers over the same SQLite & jobs store
            mcp = McpCourseServer(data_dir=data_dir)
            init_reply = mcp.handle_message(
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}
            )
            assert init_reply and init_reply["result"]["serverInfo"]["name"] == "docling-v2-studio"
            # Notifications must return None
            assert mcp.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

            tools_reply = mcp.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            tool_names = {t["name"] for t in tools_reply["result"]["tools"]}
            assert {
                "list_courses",
                "search_course_notes",
                "get_course_document",
                "list_study_guides",
                "get_study_guide",
            }.issubset(tool_names)

            lc_reply = mcp.handle_message(
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_courses", "arguments": {}}}
            )
            assert "Calculus II" in lc_reply["result"]["content"][0]["text"]

            sc_reply = mcp.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "search_course_notes", "arguments": {"query": "improper integral converges p > 1"}},
                }
            )
            assert not sc_reply["result"]["isError"]
            assert "Integration by Parts" in sc_reply["result"]["content"][0]["text"]

            doc_reply = mcp.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "get_course_document", "arguments": {"job_id": job["job_id"], "format": "markdown"}},
                }
            )
            assert "Integration by Parts" in doc_reply["result"]["content"][0]["text"]

            sg_reply = mcp.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {"name": "get_study_guide", "arguments": {"course_id": course_id, "artifact_id": art_id}},
                }
            )
            assert "Worked Solution" in sg_reply["result"]["content"][0]["text"]

            res_list = mcp.handle_message({"jsonrpc": "2.0", "id": 7, "method": "resources/list"})
            assert any(r["uri"] == f"course://{course_id}" for r in res_list["result"]["resources"])
            res_read = mcp.handle_message(
                {"jsonrpc": "2.0", "id": 8, "method": "resources/read", "params": {"uri": f"course://{course_id}"}}
            )
            assert "Calculus II" in res_read["result"]["contents"][0]["text"]

            # Also verify real subprocess stdio JSON-RPC framing (zero stdout pollution)
            import subprocess

            stdio_in = (
                _json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
                + "\n"
                + _json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
                + "\n"
                + _json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
                + "\n"
            ).encode("utf-8")
            proc = subprocess.run(
                [sys.executable, str(app_module.PROJECT_ROOT / "backend" / "mcp_server.py")],
                input=stdio_in,
                capture_output=True,
                timeout=10,
                check=True,
            )
            stdio_lines = [ln for ln in proc.stdout.decode("utf-8").splitlines() if ln.strip()]
            assert len(stdio_lines) == 2, stdio_lines
            assert _json.loads(stdio_lines[0])["id"] == 1
            assert len(_json.loads(stdio_lines[1])["result"]["tools"]) == 5

            # Delete study guide cleanly
            assert client.delete(f"/api/courses/{course_id}/study-guides/{art_id}").status_code == 200
        finally:
            app_module.service = orig_service
            app_module.rag_store = orig_rag


if __name__ == "__main__":
    test_parse_page_range()
    print("PASS: test_parse_page_range")
    test_inline_formulas_stay_inline_in_exports()
    print("PASS: test_inline_formulas_stay_inline_in_exports")
    test_wcag_audit_remediation_and_figure_enrichment()
    print("PASS: test_wcag_audit_remediation_and_figure_enrichment")
    test_epub3_lms_and_accessible_reader_exports()
    print("PASS: test_epub3_lms_and_accessible_reader_exports")
    test_hybrid_crop_specialist_detection_cropping_and_routes()
    print("PASS: test_hybrid_crop_specialist_detection_cropping_and_routes")
    test_apply_blocks_syncs_views_and_exports_while_preserving_raw_baseline()
    print("PASS: test_apply_blocks_syncs_views_and_exports_while_preserving_raw_baseline")
    test_course_rag_indexing_hybrid_search_and_cited_qa()
    print("PASS: test_course_rag_indexing_hybrid_search_and_cited_qa")
    test_study_generators_all_exports_and_mcp_server()
    print("PASS: test_study_generators_all_exports_and_mcp_server")
    test_wcag_api_routes_and_picture_ground_truth_persistence()
    print("PASS: test_wcag_api_routes_and_picture_ground_truth_persistence")
    test_sanitize_doclang_xml_repairs_latex_and_unclosed_tags()
    print("PASS: test_sanitize_doclang_xml_repairs_latex_and_unclosed_tags")
    test_converter_config_builds_all_pipelines()
    print("PASS: test_converter_config_builds_all_pipelines")
    test_api_info_and_html_conversion_end_to_end()
    print("PASS: test_api_info_and_html_conversion_end_to_end")
    test_corpus_and_ground_truth_dataset_capture()
    print("PASS: test_corpus_and_ground_truth_dataset_capture")
    print("ALL TESTS PASSED")
