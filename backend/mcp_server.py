#!/usr/bin/env python3
"""Local Model Context Protocol (MCP) stdio server for Docling v2 Studio Course Hub.

Allows external AI tools (Antigravity, Claude Desktop, Cursor, etc.) to query
indexed STEM Course Collections, search math/prose/figure chunks, and read
converted lecture notes and generated study guides with zero cloud dependencies.

Usage (MCP stdio config):
{
  "mcpServers": {
    "docling-v2-studio": {
      "command": "/path/to/docling-v2-studio/.venv/bin/python",
      "args": ["/path/to/docling-v2-studio/backend/mcp_server.py"]
    }
  }
}
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.rag_store import CourseRagStore  # noqa: E402
from backend.study_generator import _export_study_markdown  # noqa: E402

SUPPORTED_PROTOCOL_VERSIONS = {"2025-06-18", "2025-03-26", "2024-11-05"}
DEFAULT_PROTOCOL_VERSION = "2024-11-05"


class McpCourseServer:
    """Lightweight JSON-RPC 2.0 MCP handler backed by Docling v2 Studio's local SQLite & jobs store."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or (PROJECT_ROOT / "data")
        self.jobs_dir = self.data_dir / "jobs"
        self.rag_store = CourseRagStore(db_path=self.data_dir / "library.sqlite")

    def _load_job_result(self, job_id: str) -> dict[str, Any] | None:
        clean_id = str(job_id or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", clean_id):
            return None
        root = self.jobs_dir.resolve()
        candidate = (self.jobs_dir / clean_id).resolve()
        if candidate == root or not candidate.is_relative_to(root):
            return None
        result_file = candidate / "result.json"
        if not result_file.is_file():
            return None
        try:
            return json.loads(result_file.read_text(encoding="utf-8"))
        except Exception:
            return None

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "list_courses",
                "description": (
                    "List all STEM Course Collections in Docling v2 Studio, including course IDs, "
                    "codes, indexed lecture documents, chunk counts, and saved study guides."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                },
            },
            {
                "name": "search_course_notes",
                "description": (
                    "Hybrid search (SQLite FTS5 BM25 + exact LaTeX/math symbol boost + optional dense vectors) "
                    "across indexed STEM lecture notes, equations, tables, and figure descriptions. "
                    "Omit course_id to search across all courses."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Natural-language or mathematical query (e.g. 'saddle equilibrium eigenvalues' or 'Laplace transform e^{at}').",
                        },
                        "course_id": {
                            "type": "string",
                            "description": "Optional course_id from list_courses. If omitted, searches across all courses.",
                        },
                        "top_k": {
                            "type": "integer",
                            "description": "Maximum number of chunks to return (1-20, default 6).",
                            "default": 6,
                        },
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "get_course_document",
                "description": (
                    "Read the full converted Markdown or LaTeX (or a single page) of a converted lecture document by job_id."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "job_id": {
                            "type": "string",
                            "description": "job_id of the lecture document (from list_courses or search_course_notes).",
                        },
                        "format": {
                            "type": "string",
                            "enum": ["markdown", "latex"],
                            "default": "markdown",
                        },
                        "page_no": {
                            "type": "integer",
                            "description": "Optional 1-based page number (supported for markdown format).",
                        },
                    },
                    "required": ["job_id"],
                },
            },
            {
                "name": "list_study_guides",
                "description": "List saved Summary & Formula Sheets, Practice Problem Sets, and Exam Study Guides for a course.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "course_id": {
                            "type": "string",
                            "description": "Target course_id from list_courses.",
                        },
                    },
                    "required": ["course_id"],
                },
            },
            {
                "name": "get_study_guide",
                "description": "Read the full Markdown, LaTeX equations, and collapsible worked solutions of a saved study guide.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "course_id": {"type": "string"},
                        "artifact_id": {"type": "string"},
                    },
                    "required": ["course_id", "artifact_id"],
                },
            },
        ]

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        args = arguments or {}
        try:
            if name == "list_courses":
                courses = self.rag_store.list_courses()
                if not courses:
                    return self._ok("No courses exist yet in Docling v2 Studio.")
                lines = ["# Docling v2 Studio — Course Collections\n"]
                for c in courses:
                    detail = self.rag_store.get_course(c["course_id"]) or c
                    code_part = f" ({c['code']})" if c.get("code") else ""
                    lines.append(
                        f"## {c['name']}{code_part}\n"
                        f"- **course_id:** `{c['course_id']}`\n"
                        f"- **Indexed documents:** {detail.get('doc_count', 0)} ({detail.get('total_chunks', 0)} chunks)\n"
                        f"- **Saved study guides:** {len(detail.get('study_artifacts') or [])}"
                    )
                    for d in detail.get("documents") or []:
                        lines.append(
                            f"  - `{d['job_id']}` · **{d['title']}** ({d['filename']}, {d['page_count']}p, {d['chunk_count']} chunks)"
                        )
                    lines.append("")
                return self._ok("\n".join(lines))

            if name == "search_course_notes":
                query = str(args.get("query") or "").strip()
                if not query:
                    return self._err("'query' cannot be empty.")
                course_id = str(args.get("course_id") or "").strip()
                top_k = max(1, min(20, int(args.get("top_k") or 6)))
                if course_id:
                    course = self.rag_store.get_course(course_id)
                    if course is None:
                        return self._err(f"Course '{course_id}' not found.")
                    hits = self.rag_store.search_course(course_id, query, top_k=top_k)
                    header = f"Search results in **{course['name']}** (`{course_id}`) for `{query}`:"
                else:
                    hits = self.rag_store.search_all_courses(query, top_k=top_k)
                    header = f"Cross-course search results for `{query}`:"

                if not hits:
                    return self._ok(f"{header}\n\nNo matching chunks found.")

                out = [header, ""]
                for h in hits:
                    course_lbl = f"{h['course_name']} · " if h.get("course_name") else ""
                    sec = f" · Section: {h['heading_path']}" if h.get("heading_path") else ""
                    bbox_str = f" · bbox={json.dumps(h['bbox'])}" if h.get("bbox") else ""
                    out.append(
                        f"### [{h['cite_index']}] {course_lbl}{h['doc_title']} (job `{h['job_id']}`, p.{h['page_no']}, {h['kind']}{sec}{bbox_str})\n"
                        f"{h['content']}\n"
                    )
                return self._ok("\n".join(out))

            if name == "get_course_document":
                job_id = str(args.get("job_id") or "").strip()
                fmt = str(args.get("format") or "markdown").lower()
                page_no = args.get("page_no")
                job = self._load_job_result(job_id)
                if job is None:
                    return self._err(f"Job '{job_id}' not found on disk.")
                outputs = job.get("outputs") or {}
                if fmt == "latex":
                    body = outputs.get("latex") or "(No LaTeX output available)"
                elif page_no is not None:
                    by_page = outputs.get("markdown_by_page") or {}
                    body = by_page.get(str(int(page_no))) or f"(No content on page {page_no})"
                else:
                    body = outputs.get("markdown") or "(Empty Markdown)"
                header = f"# {job.get('filename', job_id)} (`{job_id}`, {job.get('page_count', 1)} page(s))\n\n"
                return self._ok(header + body)

            if name == "list_study_guides":
                course_id = str(args.get("course_id") or "").strip()
                course = self.rag_store.get_course(course_id)
                if course is None:
                    return self._err(f"Course '{course_id}' not found.")
                guides = self.rag_store.list_study_artifacts(course_id)
                if not guides:
                    return self._ok(f"No saved study guides in **{course['name']}** (`{course_id}`).")
                lines = [f"# Saved Study Guides — {course['name']}\n"]
                for g in guides:
                    focus = f" · Focus: {g['topic_focus']}" if g.get("topic_focus") else ""
                    lines.append(
                        f"- `{g['artifact_id']}` · **{g['title']}** ({g['kind']}{focus}, created {g['created_at']})"
                    )
                return self._ok("\n".join(lines))

            if name == "get_study_guide":
                course_id = str(args.get("course_id") or "").strip()
                artifact_id = str(args.get("artifact_id") or "").strip()
                art = self.rag_store.get_study_artifact(course_id, artifact_id)
                if art is None:
                    return self._err(f"Study guide '{artifact_id}' not found in course '{course_id}'.")
                return self._ok(_export_study_markdown(art))

            return self._err(f"Unknown tool '{name}'.")
        except Exception as exc:
            return self._err(f"Tool execution error: {exc}")

    def list_resources(self) -> list[dict[str, Any]]:
        resources: list[dict[str, Any]] = []
        for c in self.rag_store.list_courses():
            code = f"{c['code']} · " if c.get("code") else ""
            resources.append(
                {
                    "uri": f"course://{c['course_id']}",
                    "name": f"{code}{c['name']}",
                    "description": f"Indexed STEM course collection ({c['doc_count']} docs, {c['total_chunks']} chunks)",
                    "mimeType": "text/markdown",
                }
            )
        return resources

    def read_resource(self, uri: str) -> list[dict[str, Any]]:
        if not uri.startswith("course://"):
            raise ValueError(f"Unsupported resource URI: {uri}")
        course_id = uri[len("course://") :].strip("/")
        detail = self.rag_store.get_course(course_id)
        if detail is None:
            raise ValueError(f"Course '{course_id}' not found.")
        lines = [
            f"# {detail['name']}" + (f" ({detail['code']})" if detail.get("code") else ""),
            "",
            f"- **Course ID:** `{detail['course_id']}`",
            f"- **Documents:** {detail['doc_count']}",
            f"- **Total Chunks:** {detail['total_chunks']}",
            "",
            "## Indexed Lecture Documents",
        ]
        for d in detail.get("documents") or []:
            lines.append(f"- `{d['job_id']}`: **{d['title']}** ({d['filename']}, {d['page_count']}p)")
        guides = detail.get("study_artifacts") or []
        if guides:
            lines.extend(["", "## Saved Study Guides"])
            for g in guides:
                lines.append(f"- `{g['artifact_id']}`: **{g['title']}** ({g['kind']})")
        return [{"uri": uri, "mimeType": "text/markdown", "text": "\n".join(lines)}]

    @staticmethod
    def _ok(text: str) -> dict[str, Any]:
        return {"content": [{"type": "text", "text": text}], "isError": False}

    @staticmethod
    def _err(text: str) -> dict[str, Any]:
        return {"content": [{"type": "text", "text": text}], "isError": True}

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        """Process a single JSON-RPC 2.0 request or notification."""
        method = msg.get("method")
        msg_id = msg.get("id")
        params = msg.get("params") or {}

        # Notifications carry no 'id' and must not receive a response
        if msg_id is None:
            return None

        if method == "initialize":
            requested_ver = str(params.get("protocolVersion") or DEFAULT_PROTOCOL_VERSION)
            negotiated = requested_ver if requested_ver in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": negotiated,
                    "capabilities": {
                        "tools": {},
                        "resources": {},
                    },
                    "serverInfo": {
                        "name": "docling-v2-studio",
                        "version": "0.2.0",
                    },
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": self.list_tools()}}

        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            tool_args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
            res = self.call_tool(tool_name, tool_args)
            return {"jsonrpc": "2.0", "id": msg_id, "result": res}

        if method == "resources/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"resources": self.list_resources()}}

        if method == "resources/read":
            uri = str(params.get("uri") or "")
            try:
                contents = self.read_resource(uri)
                return {"jsonrpc": "2.0", "id": msg_id, "result": {"contents": contents}}
            except ValueError as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32602, "message": str(exc)},
                }

        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }


def run_stdio_server(data_dir: Path | None = None) -> None:
    """Serve MCP over stdio supporting both newline-delimited JSON-RPC and Content-Length framing."""
    server = McpCourseServer(data_dir=data_dir)
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer

    while True:
        first_line = stdin.readline()
        if not first_line:
            break
        stripped = first_line.strip()
        if not stripped:
            continue

        use_content_length = False
        raw_payload: bytes | None = None

        if stripped.lower().startswith(b"content-length:"):
            use_content_length = True
            length = int(stripped.split(b":", 1)[1].strip())
            # Consume remaining headers up to blank line
            while True:
                hdr = stdin.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            raw_payload = stdin.read(length)
        else:
            raw_payload = stripped

        try:
            msg = json.loads(raw_payload.decode("utf-8"))
        except Exception as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            _write_rpc(stdout, err_resp, use_content_length=use_content_length)
            continue

        reply = server.handle_message(msg)
        if reply is not None:
            _write_rpc(stdout, reply, use_content_length=use_content_length)


def _write_rpc(stdout: Any, payload: dict[str, Any], *, use_content_length: bool) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if use_content_length:
        stdout.write(f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii"))
        stdout.write(encoded)
    else:
        stdout.write(encoded + b"\n")
    stdout.flush()


if __name__ == "__main__":
    run_stdio_server()
