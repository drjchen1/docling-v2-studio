"""Course Collections, Docling AST Chunking, Hybrid SQLite Search (FTS5 + Math + Vectors), and Cited Q&A."""

from __future__ import annotations

import html
import json
import math
import re
import sqlite3
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import marko

from docling_core.transforms.chunker.hierarchical_chunker import HierarchicalChunker
from docling_core.types.doc import DoclingDocument
from docling_core.types.doc.common.reference import ProvenanceItem
from docling_core.types.doc.document import PictureItem, TableItem

from backend.accessibility import (
    _LOCAL_OPENER,
    _resolve_ollama_base_url,
    is_pure_ocr_model,
    model_supports_thinking,
    probe_ollama_model,
)
from backend.dataset import _union_prov
from backend.exporters import (
    _label_name,
    _normalize_bbox,
    _page_dimensions,
    _safe_text,
)

_EMBED_MODEL_HINTS = (
    "embed",
    "bge-",
    "minilm",
    "e5-",
    "gte-",
)

_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "did", "do", "does",
    "explain", "find", "for", "from", "give", "how", "in", "into", "is", "it",
    "list", "me", "my", "notes", "of", "on", "or", "page", "show", "summarize",
    "tell", "that", "the", "their", "them", "then", "there", "these", "this",
    "to", "was", "were", "what", "when", "where", "which", "who", "why", "with",
}


def detect_local_rag_models(timeout: float = 2.5) -> dict[str, list[dict[str, Any]]]:
    """Return installed Ollama chat/reasoning models and embedding models."""
    base_url = _resolve_ollama_base_url()
    req = urllib.request.Request(f"{base_url}/api/tags", method="GET")
    try:
        with _LOCAL_OPENER.open(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return {"chat_models": [], "embed_models": []}

    chat_models: list[dict[str, Any]] = []
    embed_models: list[dict[str, Any]] = []

    for entry in payload.get("models") or []:
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        low = name.lower()
        digest = str(entry.get("digest") or "")
        family = str((entry.get("details") or {}).get("family") or "").lower()
        size_bytes = int(entry.get("size") or 0)
        size_gb = round(size_bytes / (1024**3), 2) if size_bytes else None

        caps, probe_err = probe_ollama_model(name, digest=digest)
        if probe_err:
            continue
        is_emb_cap = bool(caps and "embedding" in caps and "completion" not in caps)
        if is_emb_cap or any(h in low for h in _EMBED_MODEL_HINTS):
            embed_models.append({"id": name, "name": name, "size_gb": size_gb})
            continue

        # Exclude non-conversational pure OCR decoders (e.g. glm-ocr) from Q&A / Study Generator models
        if is_pure_ocr_model(name, family):
            continue

        # Rank 8 GB-friendly STEM models highest for Course Q&A & Study Generation
        priority = 50
        if "qwen3.5:4b" in low:
            priority = 1
        elif "gemma4" in low and (size_gb is None or size_gb <= 5.5):
            priority = 2
        elif "qwen3.5:0.8b" in low:
            priority = 3
        elif "qwen3" in low or "qwen2.5" in low or "gemma" in low:
            priority = 4
        elif size_gb is not None and size_gb <= 5.2:
            priority = 6
        chat_models.append(
            {
                "id": name,
                "name": name,
                "size_gb": size_gb,
                "priority": priority,
            }
        )

    chat_models.sort(key=lambda m: (m["priority"], m["size_gb"] or 99.0, m["id"]))
    for m in chat_models:
        m.pop("priority", None)
    embed_models.sort(key=lambda m: (m["size_gb"] or 99.0, m["id"]))
    return {"chat_models": chat_models, "embed_models": embed_models}


def _embed_texts_ollama(texts: list[str], model: str, timeout: float = 45.0) -> list[list[float]] | None:
    """Compute normalized dense embeddings via Ollama /api/embed and unload immediately."""
    if not texts or not model:
        return None
    base_url = _resolve_ollama_base_url()
    body = {
        "model": model,
        "input": texts,
        "keep_alive": 0,
    }
    req = urllib.request.Request(
        f"{base_url}/api/embed",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with _LOCAL_OPENER.open(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        vecs = raw.get("embeddings")
        if isinstance(vecs, list) and len(vecs) == len(texts):
            out: list[list[float]] = []
            for v in vecs:
                norm = math.sqrt(sum(float(x) * float(x) for x in v)) or 1.0
                out.append([round(float(x) / norm, 5) for x in v])
            return out
    except Exception:
        return None
    return None


def _cosine_dot(v1: list[float], v2: list[float]) -> float:
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    return sum(a * b for a, b in zip(v1, v2))


def build_rag_chunks(doc: DoclingDocument, job: dict[str, Any]) -> list[dict[str, Any]]:
    """Chunk a DoclingDocument along section, equation, table, and figure boundaries with bbox provenance."""
    dims = _page_dimensions(doc)
    chunker = HierarchicalChunker()
    raw_doc_chunks = list(chunker.chunk(doc))

    # Group fine-grained adjacent prose/formula chunks within the same (page_no, heading_path)
    # up to ~680 chars so theorem statements stay attached to their equations.
    grouped: list[dict[str, Any]] = []
    pending: dict[str, Any] | None = None
    max_group_chars = 680

    def _flush_pending() -> None:
        nonlocal pending
        if pending is None:
            return
        provs: list[ProvenanceItem] = pending.pop("_provs", [])
        merged_prov = _union_prov(provs)
        norm_bbox = None
        pno = pending["page_no"]
        if merged_prov is not None and pno in dims:
            pw, ph = dims[pno]
            norm_bbox = _normalize_bbox(merged_prov.bbox, pw, ph)
        pending["bbox"] = norm_bbox
        pending["content"] = "\n\n".join(pending.pop("_parts")).strip()
        if pending["content"]:
            grouped.append(pending)
        pending = None

    last_pno = 1
    for ch in raw_doc_chunks:
        text = (ch.text or "").strip()
        if not text:
            continue
        items = list(getattr(ch.meta, "doc_items", None) or [])
        headings = [str(h).strip() for h in (getattr(ch.meta, "headings", None) or []) if str(h).strip()]
        heading_path = " › ".join(headings)

        item_provs: list[ProvenanceItem] = []
        refs: list[str] = []
        is_table = False
        is_picture = False
        for it in items:
            if isinstance(it, TableItem) or _label_name(it) == "table":
                is_table = True
            if isinstance(it, PictureItem) or _label_name(it) == "picture":
                is_picture = True
            ref = getattr(it, "self_ref", None)
            if ref and ref not in refs:
                refs.append(ref)
            item_provs.extend(getattr(it, "prov", None) or [])

        if is_picture:
            # Handled below with rich PictureMeta + figure URL
            continue

        if item_provs:
            pno = int(item_provs[0].page_no)
            last_pno = pno
        else:
            pno = last_pno

        # Format standalone formula items clearly in LaTeX delimiters if unwrapped
        if len(items) == 1 and _label_name(items[0]) == "formula" and not text.startswith(("$$", r"\[", "$")):
            text = f"$${text}$$"

        if is_table:
            _flush_pending()
            merged_prov = _union_prov(item_provs)
            norm_bbox = None
            if merged_prov is not None and pno in dims:
                pw, ph = dims[pno]
                norm_bbox = _normalize_bbox(merged_prov.bbox, pw, ph)
            grouped.append(
                {
                    "page_no": pno,
                    "kind": "table",
                    "heading_path": heading_path,
                    "self_ref": refs[0] if refs else None,
                    "refs": refs,
                    "bbox": norm_bbox,
                    "figure_url": None,
                    "content": text,
                }
            )
            continue

        if (
            pending is not None
            and pending["page_no"] == pno
            and pending["heading_path"] == heading_path
            and sum(len(p) for p in pending["_parts"]) + len(text) <= max_group_chars
        ):
            pending["_parts"].append(text)
            for r in refs:
                if r not in pending["refs"]:
                    pending["refs"].append(r)
            pending["_provs"].extend(item_provs)
        else:
            _flush_pending()
            pending = {
                "page_no": pno,
                "kind": "section",
                "heading_path": heading_path,
                "self_ref": refs[0] if refs else None,
                "refs": list(refs),
                "figure_url": None,
                "_parts": [text],
                "_provs": list(item_provs),
            }

    _flush_pending()

    # Add rich searchable chunks for every extracted figure (caption + alt + long description + chart table)
    job_figs_by_ref = {f.get("self_ref"): f for f in (job.get("figures") or []) if f.get("self_ref")}
    for idx, pic in enumerate(doc.pictures, start=1):
        ref = getattr(pic, "self_ref", f"#/pictures/{idx - 1}")
        fig_info = job_figs_by_ref.get(ref, {})
        pno = int(pic.prov[0].page_no) if getattr(pic, "prov", None) else int(fig_info.get("page_no") or 1)
        norm_bbox = fig_info.get("bbox")
        if norm_bbox is None and getattr(pic, "prov", None) and pno in dims:
            pw, ph = dims[pno]
            norm_bbox = _normalize_bbox(pic.prov[0].bbox, pw, ph)

        caption = _safe_text(fig_info.get("caption", ""))
        if not caption:
            try:
                caption = _safe_text(pic.caption_text(doc))
            except Exception:
                caption = ""

        alt_text = _safe_text(fig_info.get("alt", ""))
        long_desc = _safe_text(fig_info.get("description", ""))
        cls_label = _safe_text(fig_info.get("classification", ""))

        meta = getattr(pic, "meta", None)
        chart_lines: list[str] = []
        if meta is not None:
            if not alt_text and getattr(meta, "summary", None):
                alt_text = _safe_text(getattr(meta.summary, "text", ""))
            if not long_desc and getattr(meta, "description", None):
                long_desc = _safe_text(getattr(meta.description, "text", ""))
            if getattr(meta, "tabular_chart", None) and getattr(meta.tabular_chart, "chart_data", None):
                grid = getattr(meta.tabular_chart.chart_data, "grid", None) or []
                for row in grid[:15]:
                    vals = [_safe_text(getattr(c, "text", "")) for c in row]
                    if any(vals):
                        chart_lines.append(" | ".join(vals))

        fig_parts = [f"Figure {idx}" + (f" ({cls_label})" if cls_label else "")]
        if caption:
            fig_parts.append(f"Caption: {caption}")
        if alt_text and alt_text != caption:
            fig_parts.append(f"Summary: {alt_text}")
        if long_desc and long_desc != caption:
            fig_parts.append(f"Visual description: {long_desc}")
        if chart_lines:
            fig_parts.append("Extracted chart data:\n" + "\n".join(chart_lines))

        if len(fig_parts) > 1 or fig_info.get("url"):
            grouped.append(
                {
                    "page_no": pno,
                    "kind": "figure",
                    "heading_path": f"Figure {idx}",
                    "self_ref": ref,
                    "refs": [ref],
                    "bbox": norm_bbox,
                    "figure_url": fig_info.get("url"),
                    "content": "\n".join(fig_parts),
                }
            )

    # Sort chunks into clean page + appearance order
    for idx, ch_dict in enumerate(grouped):
        ch_dict["chunk_index"] = idx
    return grouped


def _extract_fts_query(question: str) -> tuple[str, list[str]]:
    """Build a safe SQLite FTS5 OR query plus raw math/keyword tokens for exact boosting."""
    words = re.findall(r"[A-Za-z0-9]{2,}", question.lower())
    keywords = [w for w in words if w not in _STOP_WORDS]
    if not keywords and words:
        keywords = words
    fts_expr = " OR ".join(f'"{w}"*' if len(w) >= 4 else f'"{w}"' for w in keywords[:14])

    # Capture math expressions/commands like \lambda, G'(x), x^2, bmatrix
    math_tokens: list[str] = []
    for m in re.finditer(r"\\[A-Za-z]+|[A-Za-z]'\([A-Za-z]\)|[A-Za-z0-9]+\^[A-Za-z0-9{}]+|[A-Za-z]_[0-9A-Za-z]+", question):
        tok = m.group(0).strip()
        if len(tok) >= 2 and tok not in math_tokens:
            math_tokens.append(tok)
    return fts_expr, keywords + [t.lower() for t in math_tokens]


class CourseRagStore:
    """SQLite-backed Course Collections, Docling chunk indexer, hybrid retriever, and cited Q&A engine."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS courses (
                    course_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    code TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS course_documents (
                    course_id TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    page_count INTEGER NOT NULL DEFAULT 1,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    has_embeddings INTEGER NOT NULL DEFAULT 0,
                    indexed_at TEXT NOT NULL,
                    PRIMARY KEY (course_id, job_id),
                    FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    chunk_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    course_id TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    doc_title TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    page_no INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    heading_path TEXT NOT NULL DEFAULT '',
                    self_ref TEXT,
                    refs_json TEXT NOT NULL DEFAULT '[]',
                    bbox_json TEXT,
                    figure_url TEXT,
                    content TEXT NOT NULL,
                    embedding_json TEXT,
                    FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_course_job ON chunks(course_id, job_id);

                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    course_id UNINDEXED,
                    job_id UNINDEXED,
                    search_text,
                    tokenize='unicode61'
                );

                CREATE TABLE IF NOT EXISTS study_artifacts (
                    artifact_id TEXT PRIMARY KEY,
                    course_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    topic_focus TEXT NOT NULL DEFAULT '',
                    model_used TEXT,
                    markdown_content TEXT NOT NULL,
                    citations_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_study_course ON study_artifacts(course_id, created_at DESC);
                """
            )

    def create_course(self, *, name: str, code: str = "", description: str = "") -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Course name cannot be empty.")
        slug_base = re.sub(r"[^a-z0-9]+", "-", (code.strip() + " " + clean_name).lower()).strip("-") or "course"
        course_id = f"{slug_base[:32]}-{uuid.uuid4().hex[:6]}"
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO courses (course_id, name, code, description, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (course_id, clean_name, code.strip(), description.strip(), now, now),
            )
        return self.get_course(course_id)  # type: ignore[return-value]

    def list_courses(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    c.course_id, c.name, c.code, c.description, c.created_at, c.updated_at,
                    COUNT(DISTINCT d.job_id) AS doc_count,
                    COALESCE(SUM(d.chunk_count), 0) AS total_chunks
                FROM courses c
                LEFT JOIN course_documents d ON d.course_id = c.course_id
                GROUP BY c.course_id
                ORDER BY c.updated_at DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_course(self, course_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM courses WHERE course_id = ?", (course_id,)).fetchone()
            if row is None:
                return None
            docs = conn.execute(
                """
                SELECT course_id, job_id, title, filename, page_count, chunk_count, has_embeddings, indexed_at
                FROM course_documents
                WHERE course_id = ?
                ORDER BY indexed_at DESC
                """,
                (course_id,),
            ).fetchall()
            guides = conn.execute(
                """
                SELECT artifact_id, course_id, kind, title, topic_focus, model_used, created_at
                FROM study_artifacts
                WHERE course_id = ?
                ORDER BY created_at DESC
                """,
                (course_id,),
            ).fetchall()
            result = dict(row)
            result["documents"] = [dict(d) for d in docs]
            result["study_artifacts"] = [dict(g) for g in guides]
            result["doc_count"] = len(result["documents"])
            result["total_chunks"] = sum(int(d["chunk_count"]) for d in result["documents"])
            return result

    def delete_course(self, course_id: str) -> bool:
        with self._connect() as conn:
            conn.execute("DELETE FROM chunks_fts WHERE course_id = ?", (course_id,))
            cur = conn.execute("DELETE FROM courses WHERE course_id = ?", (course_id,))
            return cur.rowcount > 0

    def courses_for_job(self, job_id: str) -> list[dict[str, Any]]:
        """List all courses that currently index a given job_id."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.course_id, c.name, c.code, d.chunk_count, d.indexed_at
                FROM course_documents d
                JOIN courses c ON c.course_id = d.course_id
                WHERE d.job_id = ?
                ORDER BY c.name ASC
                """,
                (job_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def index_job_into_course(
        self,
        *,
        course_id: str,
        job: dict[str, Any],
        custom_title: str = "",
        use_embeddings: bool = True,
    ) -> dict[str, Any]:
        """Chunk and index a converted job into a course (replacing any prior chunks for that job)."""
        course = self.get_course(course_id)
        if course is None:
            raise ValueError(f"Course '{course_id}' not found.")

        job_id = job["job_id"]
        doc = DoclingDocument.model_validate(job["outputs"]["json"])
        doc_title = custom_title.strip() or Path(job.get("filename", job_id)).stem
        chunks = build_rag_chunks(doc, job)

        embeddings: list[list[float]] | None = None
        if use_embeddings and chunks:
            rag_models = detect_local_rag_models(timeout=1.5)
            embed_list = rag_models["embed_models"]
            if embed_list:
                texts_to_embed = [
                    f"{doc_title} | {c['heading_path']}\n{c['content']}"[:1500]
                    for c in chunks
                ]
                embeddings = _embed_texts_ollama(texts_to_embed, embed_list[0]["id"])

        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute("DELETE FROM chunks_fts WHERE course_id = ? AND job_id = ?", (course_id, job_id))
            conn.execute("DELETE FROM chunks WHERE course_id = ? AND job_id = ?", (course_id, job_id))

            for idx, ch in enumerate(chunks):
                emb_json = json.dumps(embeddings[idx]) if (embeddings and idx < len(embeddings)) else None
                cur = conn.execute(
                    """
                    INSERT INTO chunks (
                        course_id, job_id, doc_title, chunk_index, page_no, kind,
                        heading_path, self_ref, refs_json, bbox_json, figure_url, content, embedding_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        course_id,
                        job_id,
                        doc_title,
                        ch["chunk_index"],
                        ch["page_no"],
                        ch["kind"],
                        ch["heading_path"],
                        ch["self_ref"],
                        json.dumps(ch["refs"]),
                        json.dumps(ch["bbox"]) if ch["bbox"] else None,
                        ch["figure_url"],
                        ch["content"],
                        emb_json,
                    ),
                )
                chunk_rowid = cur.lastrowid
                search_blob = f"{doc_title} {ch['heading_path']} {ch['content']}"
                conn.execute(
                    "INSERT INTO chunks_fts (chunk_id, course_id, job_id, search_text) VALUES (?, ?, ?, ?)",
                    (chunk_rowid, course_id, job_id, search_blob),
                )

            conn.execute(
                """
                INSERT INTO course_documents (
                    course_id, job_id, title, filename, page_count, chunk_count, has_embeddings, indexed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(course_id, job_id) DO UPDATE SET
                    title = excluded.title,
                    filename = excluded.filename,
                    page_count = excluded.page_count,
                    chunk_count = excluded.chunk_count,
                    has_embeddings = excluded.has_embeddings,
                    indexed_at = excluded.indexed_at
                """,
                (
                    course_id,
                    job_id,
                    doc_title,
                    job.get("filename", job_id),
                    int(job.get("page_count") or 1),
                    len(chunks),
                    1 if embeddings else 0,
                    now,
                ),
            )
            conn.execute("UPDATE courses SET updated_at = ? WHERE course_id = ?", (now, course_id))

        return {
            "course_id": course_id,
            "job_id": job_id,
            "title": doc_title,
            "chunk_count": len(chunks),
            "has_embeddings": bool(embeddings),
        }

    def remove_job_from_course(self, course_id: str, job_id: str) -> bool:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute("DELETE FROM chunks_fts WHERE course_id = ? AND job_id = ?", (course_id, job_id))
            conn.execute("DELETE FROM chunks WHERE course_id = ? AND job_id = ?", (course_id, job_id))
            cur = conn.execute(
                "DELETE FROM course_documents WHERE course_id = ? AND job_id = ?",
                (course_id, job_id),
            )
            if cur.rowcount > 0:
                conn.execute("UPDATE courses SET updated_at = ? WHERE course_id = ?", (now, course_id))
                return True
            return False

    def remove_job_everywhere(self, job_id: str) -> int:
        """Remove a deleted job from all courses where it was indexed."""
        memberships = self.courses_for_job(job_id)
        removed = 0
        for m in memberships:
            if self.remove_job_from_course(m["course_id"], job_id):
                removed += 1
        return removed

    def reindex_job_everywhere(self, job: dict[str, Any]) -> int:
        """Re-index an updated job across any courses it already belongs to."""
        memberships = self.courses_for_job(job["job_id"])
        for m in memberships:
            with self._connect() as conn:
                existing = conn.execute(
                    "SELECT title, has_embeddings FROM course_documents WHERE course_id = ? AND job_id = ?",
                    (m["course_id"], job["job_id"]),
                ).fetchone()
                custom_title = str(existing["title"]) if existing else ""
                had_emb = bool(existing["has_embeddings"]) if existing else False
            self.index_job_into_course(
                course_id=m["course_id"],
                job=job,
                custom_title=custom_title,
                use_embeddings=had_emb,
            )
        return len(memberships)

    def search_course(
        self,
        course_id: str,
        query: str,
        *,
        top_k: int = 6,
        job_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Hybrid Reciprocal Rank Fusion over FTS5 BM25 + exact math/symbol overlap + optional dense vectors."""
        fts_expr, tokens = _extract_fts_query(query)
        job_filter_set = set(job_ids) if job_ids else None

        with self._connect() as conn:
            all_rows = conn.execute(
                "SELECT * FROM chunks WHERE course_id = ? ORDER BY job_id, chunk_index",
                (course_id,),
            ).fetchall()
            if not all_rows:
                return []

            rows_by_id = {
                int(r["chunk_id"]): r
                for r in all_rows
                if job_filter_set is None or r["job_id"] in job_filter_set
            }
            if not rows_by_id:
                return []

            # 1. FTS5 BM25 ranking
            fts_ranks: dict[int, int] = {}
            if fts_expr:
                try:
                    fts_rows = conn.execute(
                        """
                        SELECT chunk_id, bm25(chunks_fts) AS score
                        FROM chunks_fts
                        WHERE course_id = ? AND chunks_fts MATCH ?
                        ORDER BY score ASC
                        LIMIT 40
                        """,
                        (course_id, fts_expr),
                    ).fetchall()
                    rank = 1
                    for fr in fts_rows:
                        cid = int(fr["chunk_id"])
                        if cid in rows_by_id:
                            fts_ranks[cid] = rank
                            rank += 1
                except sqlite3.OperationalError:
                    pass

        # 2. Exact math / substring token overlap ranking (catches LaTeX symbols FTS5 strips)
        overlap_scores: list[tuple[float, int]] = []
        q_low = query.strip().lower()
        for cid, row in rows_by_id.items():
            hay = f"{row['doc_title']} {row['heading_path']} {row['content']}".lower()
            hits = sum(1.0 for tok in tokens if tok in hay)
            if len(q_low) >= 4 and q_low in hay:
                hits += 2.5
            if hits > 0:
                overlap_scores.append((hits, cid))
        overlap_scores.sort(key=lambda pair: (-pair[0], pair[1]))
        overlap_ranks = {cid: idx + 1 for idx, (_, cid) in enumerate(overlap_scores)}

        # 3. Optional dense cosine similarity ranking (if chunks have embeddings & embed model exists)
        vec_ranks: dict[int, int] = {}
        any_emb = any(rows_by_id[cid]["embedding_json"] for cid in rows_by_id)
        if any_emb:
            rag_models = detect_local_rag_models(timeout=1.2)
            if rag_models["embed_models"]:
                q_vecs = _embed_texts_ollama([query], rag_models["embed_models"][0]["id"], timeout=15.0)
                if q_vecs and q_vecs[0]:
                    q_vec = q_vecs[0]
                    scored_vecs: list[tuple[float, int]] = []
                    for cid, row in rows_by_id.items():
                        if not row["embedding_json"]:
                            continue
                        c_vec = json.loads(row["embedding_json"])
                        sim = _cosine_dot(q_vec, c_vec)
                        scored_vecs.append((sim, cid))
                    scored_vecs.sort(key=lambda pair: (-pair[0], pair[1]))
                    vec_ranks = {cid: idx + 1 for idx, (_, cid) in enumerate(scored_vecs[:40])}

        # Reciprocal Rank Fusion (RRF)
        rrf_scores: dict[int, float] = {}
        for cid in rows_by_id:
            s = 0.0
            if cid in fts_ranks:
                s += 1.0 / (50.0 + fts_ranks[cid])
            if cid in overlap_ranks:
                s += 1.0 / (50.0 + overlap_ranks[cid])
            if cid in vec_ranks:
                s += 1.15 / (50.0 + vec_ranks[cid])
            if s > 0:
                rrf_scores[cid] = s

        # Fallback if user asked a broad question ("summarize everything") with 0 keyword hits
        if not rrf_scores:
            chosen_ids = list(rows_by_id.keys())[: max(1, top_k)]
        else:
            chosen_ids = [
                cid
                for cid, _ in sorted(rrf_scores.items(), key=lambda kv: (-kv[1], kv[0]))[: max(1, top_k)]
            ]

        results: list[dict[str, Any]] = []
        for idx, cid in enumerate(chosen_ids, start=1):
            r = rows_by_id[cid]
            results.append(
                {
                    "cite_index": idx,
                    "chunk_id": cid,
                    "course_id": r["course_id"],
                    "job_id": r["job_id"],
                    "doc_title": r["doc_title"],
                    "page_no": int(r["page_no"]),
                    "kind": r["kind"],
                    "heading_path": r["heading_path"],
                    "self_ref": r["self_ref"],
                    "refs": json.loads(r["refs_json"] or "[]"),
                    "bbox": json.loads(r["bbox_json"]) if r["bbox_json"] else None,
                    "figure_url": r["figure_url"],
                    "content": r["content"],
                    "score": round(rrf_scores.get(cid, 0.0), 5),
                }
            )
        return results

    def ask_course(
        self,
        *,
        course_id: str,
        question: str,
        model: str = "auto",
        top_k: int = 6,
        job_ids: list[str] | None = None,
        timeout: float = 90.0,
    ) -> dict[str, Any]:
        """Answer a student/instructor question grounded strictly in retrieved course chunks with citations."""
        clean_q = question.strip()
        if not clean_q:
            raise ValueError("Question cannot be empty.")

        course = self.get_course(course_id)
        if course is None:
            raise ValueError(f"Course '{course_id}' not found.")

        citations = self.search_course(course_id, clean_q, top_k=top_k, job_ids=job_ids)
        if not citations:
            empty_md = (
                "This course does not have any indexed documents yet. "
                "Convert a document and click **+ Add to Course** first."
            )
            return {
                "question": clean_q,
                "answer_markdown": empty_md,
                "answer_html": render_markdown_with_math_and_citations(empty_md, []),
                "model_used": None,
                "citations": [],
            }

        rag_models = detect_local_rag_models(timeout=2.0)
        resolved_model: str | None = None
        if model and model != "auto":
            resolved_model = model
        elif rag_models["chat_models"]:
            resolved_model = rag_models["chat_models"][0]["id"]

        if not resolved_model:
            fallback_lines = [
                "*(No local Ollama chat model detected — showing top retrieved course excerpts)*\n"
            ]
            for c in citations[:4]:
                fallback_lines.append(f"- [{c['cite_index']}] **{c['heading_path'] or c['kind']}**: {c['content'][:260]}")
            fallback_md = "\n".join(fallback_lines)
            return {
                "question": clean_q,
                "answer_markdown": fallback_md,
                "answer_html": render_markdown_with_math_and_citations(fallback_md, citations),
                "model_used": None,
                "citations": citations,
            }

        context_blocks: list[str] = []
        for c in citations:
            sec = f" | Section: {c['heading_path']}" if c["heading_path"] else ""
            context_blocks.append(
                f"[{c['cite_index']}] Document: {c['doc_title']} | Page: {c['page_no']} | Type: {c['kind']}{sec}\n"
                f"{c['content']}"
            )
        joined_context = "\n\n---\n\n".join(context_blocks)

        system_prompt = (
            "You are a precise STEM teaching assistant answering questions strictly from the user's indexed course notes.\n"
            "Rules:\n"
            "1. Ground every claim and formula in the numbered sources below and cite them inline like [1] or [1][3].\n"
            "2. If the provided course notes do not contain the answer, say so clearly instead of guessing.\n"
            "3. Write inline math with \\( ... \\) and display equations with \\[ ... \\].\n"
            "4. Keep explanations clear, concise, and faithful to the notation in the notes."
        )
        user_prompt = f"Course: {course['name']}\n\nIndexed Course Sources:\n{joined_context}\n\nQuestion: {clean_q}"

        base_url = _resolve_ollama_base_url()
        body: dict[str, Any] = {
            "model": resolved_model,
            "stream": False,
            "keep_alive": 0,
            "options": {
                "temperature": 0.15,
                "num_predict": 900,
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if model_supports_thinking(resolved_model):
            body["think"] = False
        req = urllib.request.Request(
            f"{base_url}/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with _LOCAL_OPENER.open(req, timeout=timeout) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            answer = str((raw.get("message") or {}).get("content") or "").strip()
            answer = re.sub(r"<think>[\s\S]*?</think>", "", answer).strip()
            # Normalize any $...$ / $$...$$ emitted by the model into \(...\) / \[...\]
            answer = re.sub(r"\$\$([\s\S]*?)\$\$", lambda m: f"\\[{m.group(1).strip()}\\]", answer)
            answer = re.sub(r"\$([^$\n]+?)\$", lambda m: f"\\({m.group(1).strip()}\\)", answer)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            answer = f"*(Ollama request failed: {exc}. Showing top matching course sources below.)*"

        return {
            "question": clean_q,
            "answer_markdown": answer,
            "answer_html": render_markdown_with_math_and_citations(answer, citations),
            "model_used": resolved_model,
            "citations": citations,
        }

    def sample_course_chunks(
        self,
        course_id: str,
        *,
        max_chunks: int = 12,
        job_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Select a balanced spread of chunks across all (or scoped) documents in a course."""
        job_filter = set(job_ids) if job_ids else None
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM chunks WHERE course_id = ? ORDER BY job_id, chunk_index",
                (course_id,),
            ).fetchall()
        filtered = [r for r in rows if job_filter is None or r["job_id"] in job_filter]
        if not filtered:
            return []

        if len(filtered) <= max_chunks:
            chosen = filtered
        else:
            # Stratified stride across reading order so every lecture contributes evenly
            step = len(filtered) / float(max_chunks)
            chosen_indices = sorted({min(len(filtered) - 1, int(i * step)) for i in range(max_chunks)})
            chosen = [filtered[idx] for idx in chosen_indices]

        out: list[dict[str, Any]] = []
        for idx, r in enumerate(chosen, start=1):
            out.append(
                {
                    "cite_index": idx,
                    "chunk_id": int(r["chunk_id"]),
                    "course_id": r["course_id"],
                    "job_id": r["job_id"],
                    "doc_title": r["doc_title"],
                    "page_no": int(r["page_no"]),
                    "kind": r["kind"],
                    "heading_path": r["heading_path"],
                    "self_ref": r["self_ref"],
                    "refs": json.loads(r["refs_json"] or "[]"),
                    "bbox": json.loads(r["bbox_json"]) if r["bbox_json"] else None,
                    "figure_url": r["figure_url"],
                    "content": r["content"],
                    "score": 1.0,
                }
            )
        return out

    def search_all_courses(self, query: str, *, top_k: int = 8) -> list[dict[str, Any]]:
        """Search across every course collection and return the highest-scoring chunks."""
        courses = self.list_courses()
        combined: list[dict[str, Any]] = []
        for c in courses:
            hits = self.search_course(c["course_id"], query, top_k=top_k)
            for h in hits:
                h["course_name"] = c["name"]
                h["course_code"] = c["code"]
                combined.append(h)
        combined.sort(key=lambda item: (-float(item.get("score") or 0.0), item["chunk_id"]))
        trimmed = combined[: max(1, top_k)]
        for idx, item in enumerate(trimmed, start=1):
            item["cite_index"] = idx
        return trimmed

    def save_study_artifact(
        self,
        *,
        course_id: str,
        kind: str,
        title: str,
        topic_focus: str,
        model_used: str | None,
        markdown_content: str,
        citations: list[dict[str, Any]],
    ) -> dict[str, Any]:
        artifact_id = f"{kind[:12].replace('_', '-')}-{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO study_artifacts (
                    artifact_id, course_id, kind, title, topic_focus, model_used,
                    markdown_content, citations_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    artifact_id,
                    course_id,
                    kind,
                    title.strip(),
                    topic_focus.strip(),
                    model_used,
                    markdown_content,
                    json.dumps(citations),
                    now,
                ),
            )
            conn.execute("UPDATE courses SET updated_at = ? WHERE course_id = ?", (now, course_id))
        return self.get_study_artifact(course_id, artifact_id)  # type: ignore[return-value]

    def list_study_artifacts(self, course_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT artifact_id, course_id, kind, title, topic_focus, model_used, created_at
                FROM study_artifacts
                WHERE course_id = ?
                ORDER BY created_at DESC
                """,
                (course_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_study_artifact(self, course_id: str, artifact_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM study_artifacts WHERE course_id = ? AND artifact_id = ?",
                (course_id, artifact_id),
            ).fetchone()
            if row is None:
                return None
            data = dict(row)
            citations = json.loads(data.pop("citations_json", "[]") or "[]")
            data["citations"] = citations
            return data

    def delete_study_artifact(self, course_id: str, artifact_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM study_artifacts WHERE course_id = ? AND artifact_id = ?",
                (course_id, artifact_id),
            )
            return cur.rowcount > 0


def render_markdown_with_math_and_citations(
    md_text: str,
    citations: list[dict[str, Any]],
) -> str:
    """Convert Markdown + LaTeX + [N] citations into clean HTML without mangling LaTeX subscripts."""
    if not md_text.strip():
        return ""

    normalized = re.sub(r"\$\$([\s\S]*?)\$\$", lambda m: f"\\[{m.group(1).strip()}\\]", md_text)
    normalized = re.sub(r"\$([^$\n]+?)\$", lambda m: f"\\({m.group(1).strip()}\\)", normalized)

    math_tokens: list[tuple[str, str]] = []

    def _stash_display(m: re.Match[str]) -> str:
        idx = len(math_tokens)
        math_tokens.append(("display", m.group(1).strip()))
        return f"\n\nMATHBLOCKTOKEN{idx}ENDTOKEN\n\n"

    def _stash_inline(m: re.Match[str]) -> str:
        idx = len(math_tokens)
        math_tokens.append(("inline", m.group(1).strip()))
        return f"MATHINLINETOKEN{idx}ENDTOKEN"

    protected = re.sub(r"\\\[([\s\S]*?)\\\]", _stash_display, normalized)
    protected = re.sub(r"\\\(([\s\S]*?)\\\)", _stash_inline, protected)

    cite_map = {int(c["cite_index"]): c for c in citations if "cite_index" in c}
    if cite_map:
        # Expand multi-citations like [1, 2] or [1, 3] into [1][2]
        def _expand_multi_cite(m: re.Match[str]) -> str:
            nums = [n.strip() for n in m.group(1).split(",")]
            if all(n.isdigit() and int(n) in cite_map for n in nums):
                return "".join(f"CITETOKEN{int(n)}ENDTOKEN" for n in nums)
            return m.group(0)

        protected = re.sub(r"\[(\d+(?:\s*,\s*\d+)+)\]", _expand_multi_cite, protected)

        def _stash_single_cite(m: re.Match[str]) -> str:
            num = int(m.group(1))
            if num in cite_map:
                return f"CITETOKEN{num}ENDTOKEN"
            return m.group(0)

        protected = re.sub(r"\[(\d+)\]", _stash_single_cite, protected)

    rendered = marko.convert(protected)

    # Restore display and inline math cleanly for MathJax
    for idx, (kind, tex) in enumerate(math_tokens):
        escaped_tex = html.escape(tex, quote=False)
        if kind == "display":
            block_html = f'<div class="doc-formula">\\[{escaped_tex}\\]</div>'
            rendered = re.sub(
                rf"<p>\s*MATHBLOCKTOKEN{idx}ENDTOKEN\s*</p>|MATHBLOCKTOKEN{idx}ENDTOKEN",
                lambda _m, bh=block_html: bh,
                rendered,
            )
        else:
            inline_html = f"\\({escaped_tex}\\)"
            rendered = rendered.replace(f"MATHINLINETOKEN{idx}ENDTOKEN", inline_html)

    # Restore interactive citation buttons
    for num, c in cite_map.items():
        short_doc = str(c.get("doc_title") or "Doc")
        if len(short_doc) > 22:
            short_doc = short_doc[:20].rstrip() + "…"
        pno = int(c.get("page_no") or 1)
        sec = f" · {c['heading_path']}" if c.get("heading_path") else ""
        aria = html.escape(
            f"Jump to source {num}: {c.get('doc_title', 'Document')}, page {pno}{sec}",
            quote=True,
        )
        pill_html = (
            f'<button type="button" class="cite-pill" data-cite="{num}" aria-label="{aria}">'
            f"[{num} · {html.escape(short_doc)} p.{pno}]"
            f"</button>"
        )
        rendered = rendered.replace(f"CITETOKEN{num}ENDTOKEN", pill_html)

    return rendered
