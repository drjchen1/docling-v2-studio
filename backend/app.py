"""FastAPI application for Docling v2 Studio."""

from __future__ import annotations

import asyncio
import os
import re
import sys
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")
# Prefer standard HTTPS over hf_xet CAS (avoids 3-minute xethub proxy/firewall hangs on macOS)
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from backend.accessibility import detect_broken_ollama_models, detect_local_vision_models  # noqa: E402
from backend.converter import (  # noqa: E402
    SUPPORTED_EXTENSIONS,
    ConversionConfig,
    DoclingStudioService,
    list_pipelines,
)
from backend.dataset import (  # noqa: E402
    DatasetStore,
    EditedBlock,
    SaveGroundTruthRequest,
)
from backend.exporters import wrap_standalone_accessible_html  # noqa: E402
from backend.rag_store import CourseRagStore, detect_local_rag_models  # noqa: E402
from backend.study_generator import (  # noqa: E402
    StudyKind,
    export_study_artifact,
    generate_course_study_artifact,
    render_study_html,
)

FRONTEND_DIR = PROJECT_ROOT / "frontend"
DATA_DIR = PROJECT_ROOT / "data"
CORPUS_DIR = PROJECT_ROOT / "corpus"
DATASET_DIR = PROJECT_ROOT / "dataset"

service = DoclingStudioService(data_dir=DATA_DIR)
dataset_store = DatasetStore(dataset_dir=DATASET_DIR, corpus_dir=CORPUS_DIR)
rag_store = CourseRagStore(db_path=DATA_DIR / "library.sqlite")


def _attach_job_courses(job: dict[str, Any]) -> dict[str, Any]:
    if "job_id" in job:
        job["courses"] = rag_store.courses_for_job(job["job_id"])
    return job

app = FastAPI(
    title="Docling v2 Studio",
    description="Standalone document conversion workbench powered purely by Docling v2.",
    version="0.1.0",
)

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


def _parse_bool(value: str | bool) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _safe_asset_file(job_id: str, subdir: str, filename: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9._-]+", filename):
        raise HTTPException(status_code=400, detail="Invalid filename.")
    job_dir = service._safe_job_dir(job_id)
    if job_dir is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    target = (job_dir / subdir / filename).resolve()
    parent = (job_dir / subdir).resolve()
    if target == parent or not target.is_relative_to(parent) or not target.is_file():
        raise HTTPException(status_code=404, detail="Asset not found.")
    return target


@app.get("/", response_class=HTMLResponse)
async def serve_index() -> FileResponse:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=500, detail="Frontend index.html is missing.")
    return FileResponse(index_path)


def _github_heading_slug(raw_html_inner: str) -> str:
    plain = re.sub(r"<[^>]+>", "", raw_html_inner)
    plain = plain.replace("&amp;", "").replace("&lt;", "").replace("&gt;", "").strip().lower()
    slug = re.sub(r"[^a-z0-9 -]", "", plain)
    return slug.replace(" ", "-")


@app.get("/help", response_class=HTMLResponse)
async def serve_help() -> HTMLResponse:
    help_path = PROJECT_ROOT / "HELP.md"
    if not help_path.is_file():
        raise HTTPException(status_code=404, detail="HELP.md not found.")
    import html as _html
    import marko

    md_source = help_path.read_text(encoding="utf-8")
    # Strip top H1 since wrap_standalone_accessible_html renders the page <h1>
    md_body = re.sub(r"^#\s+[^\n]+\n+", "", md_source, count=1)
    rendered = marko.convert(md_body)
    rendered = re.sub(
        r"<h([2-4])>([\s\S]*?)</h\1>",
        lambda m: f'<h{m.group(1)} id="{_html.escape(_github_heading_slug(m.group(2)), quote=True)}">{m.group(2)}</h{m.group(1)}>',
        rendered,
    )
    page_html = wrap_standalone_accessible_html(
        title="Docling v2 Studio — User & Accessibility Guide",
        body_html=rendered,
        pipeline_label="HELP.md Reference",
    )
    return HTMLResponse(content=page_html)


_FAVICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>"
    "<rect width='64' height='64' rx='14' fill='#1d4ed8'/>"
    "<text x='50%' y='54%' dominant-baseline='middle' text-anchor='middle' "
    "fill='white' font-family='system-ui,sans-serif' font-weight='700' font-size='28'>D2</text>"
    "</svg>"
)


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    return Response(content=_FAVICON_SVG, media_type="image/svg+xml")


@app.get("/apple-touch-icon.png", include_in_schema=False)
@app.get("/apple-touch-icon-precomposed.png", include_in_schema=False)
async def apple_touch_icon() -> Response:
    return Response(status_code=204)


@app.get("/api/info")
async def get_info() -> dict[str, Any]:
    vision_models, rag_models = await asyncio.gather(
        asyncio.to_thread(detect_local_vision_models),
        asyncio.to_thread(detect_local_rag_models),
    )
    broken_ollama_models = await asyncio.to_thread(detect_broken_ollama_models)
    return {
        "hardware": service.hardware,
        "pipelines": list_pipelines(service.hardware, service.models_dir),
        "vision_models": vision_models,
        "broken_ollama_models": broken_ollama_models,
        "rag_models": rag_models,
        "supported_extensions": sorted(SUPPORTED_EXTENSIONS),
        "loaded_pipeline": str(service._cached_key[0]) if service._cached_key else None,
        "mcp_server": {
            "command": sys.executable,
            "args": [str(PROJECT_ROOT / "backend" / "mcp_server.py")],
        },
    }


@app.post("/api/convert")
async def convert_document(
    file: UploadFile = File(...),
    pipeline: str = Form("granite_docling_v2_500m"),
    vlm_engine: str = Form("auto"),
    do_ocr: str = Form("true"),
    do_formula_enrichment: str = Form("true"),
    do_table_structure: str = Form("true"),
    do_code_enrichment: str = Form("false"),
    do_picture_classification: str = Form("false"),
    do_picture_description: str = Form("false"),
    figure_enrichment_mode: str = Form("context"),
    figure_vlm_model: str = Form("auto"),
    auto_fix_wcag: str = Form("true"),
    hybrid_crop_ocr: str = Form("false"),
    crop_vlm_model: str = Form("auto"),
    images_scale: float = Form(2.0),
    page_range: str = Form(""),
) -> JSONResponse:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Uploaded file must have a filename.")

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    try:
        config = ConversionConfig(
            pipeline=pipeline,  # type: ignore[arg-type]
            vlm_engine=vlm_engine,  # type: ignore[arg-type]
            do_ocr=_parse_bool(do_ocr),
            do_formula_enrichment=_parse_bool(do_formula_enrichment),
            do_table_structure=_parse_bool(do_table_structure),
            do_code_enrichment=_parse_bool(do_code_enrichment),
            do_picture_classification=_parse_bool(do_picture_classification),
            do_picture_description=_parse_bool(do_picture_description),
            figure_enrichment_mode=figure_enrichment_mode,  # type: ignore[arg-type]
            figure_vlm_model=figure_vlm_model.strip() or "auto",
            auto_fix_wcag=_parse_bool(auto_fix_wcag),
            hybrid_crop_ocr=_parse_bool(hybrid_crop_ocr),
            crop_vlm_model=crop_vlm_model.strip() or "auto",
            images_scale=images_scale,
            page_range=page_range.strip() or None,
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid conversion configuration: {exc}") from exc

    try:
        result = await asyncio.to_thread(
            service.convert_file,
            file.filename,
            file_bytes,
            config,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Docling conversion failed: {exc}") from exc

    return JSONResponse(content=_attach_job_courses(result))


@app.post("/api/jobs/{job_id}/reconvert")
async def reconvert_job(
    job_id: str,
    pipeline: str = Form("granite_docling_v2_500m"),
    vlm_engine: str = Form("auto"),
    do_ocr: str = Form("true"),
    do_formula_enrichment: str = Form("true"),
    do_table_structure: str = Form("true"),
    do_code_enrichment: str = Form("false"),
    do_picture_classification: str = Form("false"),
    do_picture_description: str = Form("false"),
    figure_enrichment_mode: str = Form("context"),
    figure_vlm_model: str = Form("auto"),
    auto_fix_wcag: str = Form("true"),
    hybrid_crop_ocr: str = Form("false"),
    crop_vlm_model: str = Form("auto"),
    images_scale: float = Form(2.0),
    page_range: str = Form(""),
) -> JSONResponse:
    """Re-run conversion on a previously uploaded document with a different pipeline/options."""
    existing = service.get_job(job_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    job_dir = service._safe_job_dir(job_id)
    assert job_dir is not None
    source_files = list(job_dir.glob("source.*"))
    if not source_files:
        raise HTTPException(status_code=404, detail="Original source file no longer exists.")

    file_bytes = source_files[0].read_bytes()
    original_filename = existing["filename"]

    try:
        config = ConversionConfig(
            pipeline=pipeline,  # type: ignore[arg-type]
            vlm_engine=vlm_engine,  # type: ignore[arg-type]
            do_ocr=_parse_bool(do_ocr),
            do_formula_enrichment=_parse_bool(do_formula_enrichment),
            do_table_structure=_parse_bool(do_table_structure),
            do_code_enrichment=_parse_bool(do_code_enrichment),
            do_picture_classification=_parse_bool(do_picture_classification),
            do_picture_description=_parse_bool(do_picture_description),
            figure_enrichment_mode=figure_enrichment_mode,  # type: ignore[arg-type]
            figure_vlm_model=figure_vlm_model.strip() or "auto",
            auto_fix_wcag=_parse_bool(auto_fix_wcag),
            hybrid_crop_ocr=_parse_bool(hybrid_crop_ocr),
            crop_vlm_model=crop_vlm_model.strip() or "auto",
            images_scale=images_scale,
            page_range=page_range.strip() or None,
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid conversion configuration: {exc}") from exc

    try:
        result = await asyncio.to_thread(
            service.convert_file,
            original_filename,
            file_bytes,
            config,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Docling conversion failed: {exc}") from exc

    return JSONResponse(content=_attach_job_courses(result))


@app.get("/api/jobs")
async def get_jobs() -> dict[str, Any]:
    return {"jobs": service.list_jobs()}


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str) -> JSONResponse:
    job = service.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return JSONResponse(content=_attach_job_courses(job))


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str) -> dict[str, Any]:
    deleted = service.delete_job(job_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Job not found.")
    await asyncio.to_thread(rag_store.remove_job_everywhere, job_id)
    return {"deleted": True, "job_id": job_id}


@app.get("/api/jobs/{job_id}/pages/{filename}")
async def get_page_image(job_id: str, filename: str) -> FileResponse:
    path = _safe_asset_file(job_id, "pages", filename)
    return FileResponse(path, media_type="image/png")


@app.get("/api/jobs/{job_id}/figures/{filename}")
async def get_figure_image(job_id: str, filename: str) -> FileResponse:
    path = _safe_asset_file(job_id, "figures", filename)
    return FileResponse(path, media_type="image/png")


@app.get("/api/jobs/{job_id}/export/{fmt}")
async def download_export(job_id: str, fmt: str) -> FileResponse:
    found = service.get_export_file(job_id, fmt)
    if found is None:
        raise HTTPException(status_code=404, detail=f"Export '{fmt}' not found for job.")
    path, media_type = found
    return FileResponse(path, media_type=media_type, filename=path.name)


class EnrichFiguresRequest(BaseModel):
    mode: Literal["context", "vlm"] = "vlm"
    vlm_model: str = "auto"
    target_ref: str | None = None


@app.post("/api/jobs/{job_id}/enrich-figures")
async def enrich_job_figures(job_id: str, req: EnrichFiguresRequest) -> JSONResponse:
    updated = await asyncio.to_thread(
        service.enrich_job_figures,
        job_id,
        mode=req.mode,
        vlm_model=req.vlm_model,
        target_ref=req.target_ref,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    await asyncio.to_thread(rag_store.reindex_job_everywhere, updated)
    return JSONResponse(content=_attach_job_courses(updated))


@app.post("/api/jobs/{job_id}/wcag-autofix")
async def remediate_job_wcag(job_id: str) -> JSONResponse:
    updated = await asyncio.to_thread(service.remediate_job_wcag, job_id)
    if updated is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    await asyncio.to_thread(rag_store.reindex_job_everywhere, updated)
    return JSONResponse(content=_attach_job_courses(updated))


class HybridRefineRequest(BaseModel):
    model: str = "auto"
    target_refs: list[str] | None = None
    max_crops: int = 8


@app.post("/api/jobs/{job_id}/hybrid-refine")
async def hybrid_refine_job(job_id: str, req: HybridRefineRequest) -> JSONResponse:
    updated = await asyncio.to_thread(
        service.refine_job_crops,
        job_id,
        model=req.model,
        target_refs=req.target_refs,
        max_crops=req.max_crops,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    await asyncio.to_thread(rag_store.reindex_job_everywhere, updated)
    return JSONResponse(content=_attach_job_courses(updated))


class RereadCropRequest(BaseModel):
    refs: list[str]
    label: str = "text"
    model: str = "auto"


@app.post("/api/jobs/{job_id}/reread-crop")
async def reread_single_crop(job_id: str, req: RereadCropRequest) -> JSONResponse:
    if not req.refs:
        raise HTTPException(status_code=400, detail="At least one block ref is required.")
    try:
        result = await asyncio.to_thread(
            service.reread_single_crop,
            job_id,
            refs=req.refs,
            label=req.label,
            model=req.model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return JSONResponse(content=result)


@app.post("/api/unload")
async def unload_models() -> dict[str, Any]:
    return await asyncio.to_thread(service.unload_models)


# ---------------- Handwriting Corpus & Ground-Truth Dataset API ----------------

@app.get("/corpus", response_class=HTMLResponse)
async def serve_corpus_index() -> FileResponse:
    index_path = CORPUS_DIR / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=404, detail="Corpus index not generated yet.")
    return FileResponse(index_path)


@app.get("/corpus/{filename}")
async def serve_corpus_doc(filename: str) -> FileResponse:
    if not re.fullmatch(r"[A-Za-z0-9._-]+", filename):
        raise HTTPException(status_code=400, detail="Invalid corpus filename.")
    target = (CORPUS_DIR / filename).resolve()
    parent = CORPUS_DIR.resolve()
    if target == parent or not target.is_relative_to(parent) or not target.is_file():
        raise HTTPException(status_code=404, detail="Corpus document not found.")
    media = "application/json" if filename.endswith(".json") else "text/html; charset=utf-8"
    return FileResponse(target, media_type=media)


@app.get("/api/corpus")
async def get_corpus() -> dict[str, Any]:
    corpus = dataset_store.load_corpus_manifest()
    all_samples = dataset_store.list_samples()
    manifest_ids = {c["id"] for c in corpus}
    custom_samples = sorted(
        (s for s in all_samples if s.get("doc_id") not in manifest_ids),
        key=lambda s: str(s.get("updated_at") or ""),
        reverse=True,
    )
    return {
        "corpus": corpus,
        "custom_samples": custom_samples,
        "saved_count": len(all_samples),
    }


class ApplyBlocksRequest(BaseModel):
    blocks: list[EditedBlock] = []
    reset_to_raw: bool = False


@app.get("/api/jobs/{job_id}/blocks")
async def get_job_blocks(job_id: str) -> dict[str, Any]:
    payload = await asyncio.to_thread(service.get_editor_blocks_payload, job_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return payload


@app.post("/api/jobs/{job_id}/apply-blocks")
async def apply_job_blocks(job_id: str, req: ApplyBlocksRequest) -> JSONResponse:
    try:
        updated = await asyncio.to_thread(
            service.apply_job_blocks,
            job_id,
            req.blocks,
            reset_to_raw=req.reset_to_raw,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to apply block edits: {exc}") from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    await asyncio.to_thread(rag_store.reindex_job_everywhere, updated)
    return JSONResponse(content=_attach_job_courses(updated))


@app.post("/api/dataset/save")
async def save_dataset_sample(req: SaveGroundTruthRequest) -> JSONResponse:
    job = service.get_job(req.job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    job_dir = service._safe_job_dir(req.job_id)
    if job_dir is None:
        raise HTTPException(status_code=404, detail="Job directory not found.")
    try:
        saved = await asyncio.to_thread(dataset_store.save_ground_truth, req, job, job_dir)
        updated_job = await asyncio.to_thread(service.apply_job_blocks, req.job_id, req.blocks)
        if updated_job is not None:
            await asyncio.to_thread(rag_store.reindex_job_everywhere, updated_job)
            saved["updated_job"] = _attach_job_courses(updated_job)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save ground truth: {exc}") from exc
    return JSONResponse(content=saved)


@app.get("/api/dataset")
async def list_dataset_samples() -> dict[str, Any]:
    return {"samples": dataset_store.list_samples()}


@app.get("/api/dataset/{doc_id}")
async def get_dataset_sample(doc_id: str) -> JSONResponse:
    sample = dataset_store.get_sample(doc_id)
    if sample is None:
        raise HTTPException(status_code=404, detail="Dataset sample not found.")
    return JSONResponse(content=sample)


@app.post("/api/dataset/{doc_id}/open")
async def open_dataset_sample_into_workbench(doc_id: str) -> JSONResponse:
    sample = dataset_store.get_sample(doc_id)
    if sample is None:
        raise HTTPException(status_code=404, detail="Dataset sample not found.")
    meta = sample.get("meta") or {}
    job_id = str(meta.get("job_id") or "").strip()
    job = service.get_job(job_id) if job_id else None
    if job is None:
        safe_id = dataset_store._safe_doc_id(doc_id)
        sample_dir = dataset_store.dataset_dir / safe_id
        job = await asyncio.to_thread(service.restore_job_from_dataset_sample, sample_dir, meta)
        if job is None:
            raise HTTPException(status_code=404, detail="Saved sample has no restorable document JSON.")
    return JSONResponse(content={"sample": sample, "job": _attach_job_courses(job)})


@app.delete("/api/dataset/{doc_id}")
async def delete_dataset_sample(doc_id: str) -> dict[str, Any]:
    deleted = await asyncio.to_thread(dataset_store.delete_sample, doc_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Dataset sample not found.")
    return {"deleted": True, "doc_id": doc_id}


@app.get("/api/dataset/{doc_id}/download/{variant}/{fmt}")
async def download_dataset_file(doc_id: str, variant: str, fmt: str) -> FileResponse:
    found = dataset_store.get_sample_file(doc_id, variant, fmt)
    if found is None:
        raise HTTPException(status_code=404, detail="Dataset artifact not found.")
    path, media_type = found
    return FileResponse(path, media_type=media_type, filename=f"{doc_id}_{variant}_{path.name}")


# ---------------- Course Collections, Hybrid RAG & Cited Q&A API ----------------

class CreateCourseRequest(BaseModel):
    name: str
    code: str = ""
    description: str = ""


class IndexCourseDocumentRequest(BaseModel):
    job_id: str
    title: str = ""
    use_embeddings: bool = True


class SearchCourseRequest(BaseModel):
    query: str
    top_k: int = 6
    job_ids: list[str] | None = None


class AskCourseRequest(BaseModel):
    question: str
    model: str = "auto"
    top_k: int = 6
    job_ids: list[str] | None = None


@app.get("/api/courses")
async def list_courses() -> dict[str, Any]:
    courses = await asyncio.to_thread(rag_store.list_courses)
    return {"courses": courses}


@app.post("/api/courses")
async def create_course(req: CreateCourseRequest) -> JSONResponse:
    try:
        created = await asyncio.to_thread(
            rag_store.create_course,
            name=req.name,
            code=req.code,
            description=req.description,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(content=created)


@app.get("/api/courses/{course_id}")
async def get_course(course_id: str) -> JSONResponse:
    course = await asyncio.to_thread(rag_store.get_course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="Course not found.")
    return JSONResponse(content=course)


@app.delete("/api/courses/{course_id}")
async def delete_course(course_id: str) -> dict[str, Any]:
    deleted = await asyncio.to_thread(rag_store.delete_course, course_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Course not found.")
    return {"deleted": True, "course_id": course_id}


@app.post("/api/courses/{course_id}/documents")
async def add_document_to_course(course_id: str, req: IndexCourseDocumentRequest) -> JSONResponse:
    job = service.get_job(req.job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    if (service.hardware.get("ram_gb") or 16) <= 10 and req.use_embeddings:
        await asyncio.to_thread(service.unload_models)
    try:
        indexed = await asyncio.to_thread(
            rag_store.index_job_into_course,
            course_id=course_id,
            job=job,
            custom_title=req.title,
            use_embeddings=req.use_embeddings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    course = await asyncio.to_thread(rag_store.get_course, course_id)
    job_courses = await asyncio.to_thread(rag_store.courses_for_job, req.job_id)
    return JSONResponse(
        content={
            "indexed": indexed,
            "course": course,
            "job_courses": job_courses,
        }
    )


@app.delete("/api/courses/{course_id}/documents/{job_id}")
async def remove_document_from_course(course_id: str, job_id: str) -> JSONResponse:
    removed = await asyncio.to_thread(rag_store.remove_job_from_course, course_id, job_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Document not found in course.")
    course = await asyncio.to_thread(rag_store.get_course, course_id)
    job_courses = await asyncio.to_thread(rag_store.courses_for_job, job_id)
    return JSONResponse(
        content={
            "removed": True,
            "course": course,
            "job_courses": job_courses,
        }
    )


@app.post("/api/courses/{course_id}/search")
async def search_course(course_id: str, req: SearchCourseRequest) -> JSONResponse:
    course = await asyncio.to_thread(rag_store.get_course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="Course not found.")
    results = await asyncio.to_thread(
        rag_store.search_course,
        course_id,
        req.query,
        top_k=max(1, min(20, req.top_k)),
        job_ids=req.job_ids,
    )
    return JSONResponse(content={"results": results})


@app.post("/api/courses/{course_id}/ask")
async def ask_course(course_id: str, req: AskCourseRequest) -> JSONResponse:
    if (service.hardware.get("ram_gb") or 16) <= 10:
        await asyncio.to_thread(service.unload_models)
    try:
        result = await asyncio.to_thread(
            rag_store.ask_course,
            course_id=course_id,
            question=req.question,
            model=req.model,
            top_k=max(1, min(12, req.top_k)),
            job_ids=req.job_ids,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(content=result)


class GenerateStudyGuideRequest(BaseModel):
    kind: StudyKind = "summary_sheet"
    topic_focus: str = ""
    problem_count: int = 4
    model: str = "auto"
    job_ids: list[str] | None = None


@app.get("/api/courses/{course_id}/study-guides")
async def list_course_study_guides(course_id: str) -> dict[str, Any]:
    course = await asyncio.to_thread(rag_store.get_course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="Course not found.")
    guides = await asyncio.to_thread(rag_store.list_study_artifacts, course_id)
    return {"study_artifacts": guides}


@app.post("/api/courses/{course_id}/study-guides")
async def create_course_study_guide(course_id: str, req: GenerateStudyGuideRequest) -> JSONResponse:
    if (service.hardware.get("ram_gb") or 16) <= 10:
        await asyncio.to_thread(service.unload_models)
    try:
        generated = await asyncio.to_thread(
            generate_course_study_artifact,
            rag_store,
            course_id=course_id,
            kind=req.kind,
            topic_focus=req.topic_focus,
            problem_count=req.problem_count,
            model=req.model,
            job_ids=req.job_ids,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(content=generated)


@app.get("/api/courses/{course_id}/study-guides/{artifact_id}")
async def get_course_study_guide(course_id: str, artifact_id: str) -> JSONResponse:
    artifact = await asyncio.to_thread(rag_store.get_study_artifact, course_id, artifact_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail="Study guide not found.")
    artifact["rendered_html"] = render_study_html(
        artifact["markdown_content"],
        artifact.get("citations") or [],
        interactive_citations=True,
    )
    return JSONResponse(content=artifact)


@app.delete("/api/courses/{course_id}/study-guides/{artifact_id}")
async def delete_course_study_guide(course_id: str, artifact_id: str) -> dict[str, Any]:
    deleted = await asyncio.to_thread(rag_store.delete_study_artifact, course_id, artifact_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Study guide not found.")
    return {"deleted": True, "artifact_id": artifact_id}


@app.get("/api/courses/{course_id}/study-guides/{artifact_id}/export/{fmt}")
async def export_course_study_guide(course_id: str, artifact_id: str, fmt: str) -> Response:
    artifact = await asyncio.to_thread(rag_store.get_study_artifact, course_id, artifact_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail="Study guide not found.")
    exported = await asyncio.to_thread(export_study_artifact, artifact, fmt)
    if exported is None:
        raise HTTPException(status_code=404, detail=f"Unsupported study guide export format '{fmt}'.")
    content_bytes, media_type, download_name = exported
    return Response(
        content=content_bytes,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
    )
