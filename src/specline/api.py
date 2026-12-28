"""FastAPI application: REST API, Streamable HTTP MCP (/mcp), and PWA static serving."""

from __future__ import annotations

import math
import posixpath
import re
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import URLPath
from starlette.routing import BaseRoute, Match, NoMatchFound
from starlette.types import ASGIApp, Receive, Scope, Send

from specline.config import DEFAULT_HOST, resolve_db_path, resolve_frontend_dist
from specline.db import _UNSET, ConflictError, Database, NotFoundError
from specline.mcp_server import create_mcp_server
from specline.models import (
    CommentCreate,
    CycleCreate,
    CycleUpdate,
    DependencyCreate,
    IssueCreate,
    IssuePriority,
    IssueStatus,
    IssueUpdate,
    LabelCreate,
    MilestoneCreate,
    MilestoneUpdate,
    ProjectCreate,
    ProjectUpdate,
    SpecCreate,
    SpecStatus,
    SpecUpdate,
)


class _ExactPathASGIRoute(BaseRoute):
    """Forward exact /mcp (and /mcp/) requests to the MCP ASGI app without 307 redirects."""

    def __init__(self, path: str, asgi_app: ASGIApp, name: str = "mcp") -> None:
        self.path = path.rstrip("/")
        self.asgi_app = asgi_app
        self.name = name

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        if scope["type"] == "http":
            req_path = scope.get("path", "").rstrip("/")
            if req_path == self.path:
                return Match.FULL, {"endpoint": self.asgi_app}
        return Match.NONE, {}

    def url_path_for(self, name: str, /, **path_params: Any) -> URLPath:
        if name == self.name and not path_params:
            return URLPath(self.path)
        raise NoMatchFound(name, path_params)

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Normalize /mcp/ to /mcp so the mounted MCP Starlette app always matches.
        if scope.get("path") != self.path:
            scope = dict(scope)
            scope["path"] = self.path
        await self.asgi_app(scope, receive, send)


class _SpaFallbackRoute(BaseRoute):
    """Serve static assets and SPA index.html for non-API GET/HEAD paths without eclipsing 405 on /api/*."""

    def __init__(self, dist_dir: Path, name: str = "serve_spa") -> None:
        self.dist_dir = dist_dir
        self.name = name

    @staticmethod
    def _normalize_path(raw_path: str) -> str:
        if not raw_path:
            return "/"
        collapsed = re.sub(r"/+", "/", raw_path)
        norm = posixpath.normpath(collapsed)
        norm = re.sub(r"/+", "/", norm)
        if not norm.startswith("/"):
            norm = f"/{norm}"
        return norm

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        if scope["type"] != "http":
            return Match.NONE, {}
        norm_path = self._normalize_path(scope.get("path", ""))
        if norm_path in ("/api", "/mcp") or norm_path.startswith(("/api/", "/mcp/")):
            return Match.NONE, {}
        method = scope.get("method", "GET")
        if method not in ("GET", "HEAD"):
            return Match.PARTIAL, {"methods": {"GET", "HEAD"}}
        return Match.FULL, {"endpoint": self._serve, "path_params": {"full_path": norm_path.lstrip("/")}}

    def url_path_for(self, name: str, /, **path_params: Any) -> URLPath:
        if name == self.name:
            full_path = str(path_params.get("full_path", "")).lstrip("/")
            return URLPath(f"/{full_path}")
        raise NoMatchFound(name, path_params)

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        method = scope.get("method", "GET")
        if method not in ("GET", "HEAD"):
            response = PlainTextResponse(
                "Method Not Allowed", status_code=405, headers={"Allow": "GET, HEAD"}
            )
            await response(scope, receive, send)
            return
        norm_path = self._normalize_path(scope.get("path", ""))
        full_path = norm_path.lstrip("/")
        response = self._serve(full_path)
        await response(scope, receive, send)

    def _serve(self, full_path: str):
        if "\x00" in full_path:
            return JSONResponse(status_code=400, content={"detail": "Invalid path"})
        if full_path:
            asset = _safe_dist_file(self.dist_dir, full_path)
            if asset is not None:
                if asset.name == "sw.js":
                    return FileResponse(
                        asset,
                        media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"},
                    )
                if full_path.startswith("icons/") or full_path == "manifest.webmanifest":
                    return FileResponse(asset, headers={"Cache-Control": "no-cache"})
                return FileResponse(asset)
            if full_path.startswith(("assets/", "icons/")):
                return JSONResponse(status_code=404, content={"detail": "Static asset not found"})
        index_file = _safe_dist_file(self.dist_dir, "index.html")
        if index_file is not None:
            return FileResponse(
                index_file,
                media_type="text/html; charset=utf-8",
                headers={"Cache-Control": "no-cache"},
            )
        return HTMLResponse(
            content=(
                "<!doctype html><html><body style='font-family:sans-serif;padding:2rem;"
                "background:#0f1115;color:#e5e7eb'><h1>Specline backend is running</h1>"
                "<p>Frontend build not found in <code>frontend/dist/</code>.</p>"
                "<p>Run: <code>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</code></p>"
                "<p>API health: <a style='color:#818cf8' href='/api/health'>/api/health</a> · "
                "MCP endpoint: <code>/mcp</code></p></body></html>"
            ),
            status_code=200,
        )


def _sanitize_json_value(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(v) for v in value]
    return value


def _safe_dist_file(dist_dir: Path, rel_path: str) -> Path | None:
    if "\x00" in rel_path:
        return None
    try:
        root = dist_dir.resolve()
        candidate = (root / rel_path).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            return candidate
    except (OSError, ValueError):
        return None
    return None


def create_app(
    *,
    db_path: str | Path | None = None,
    frontend_dist: str | Path | None = None,
    host: str = DEFAULT_HOST,
) -> FastAPI:
    resolved_db = resolve_db_path(db_path)
    dist_dir = resolve_frontend_dist(frontend_dist)
    db = Database(resolved_db)
    mcp_server = create_mcp_server(db)
    transport_security = (
        TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[
                "127.0.0.1:*",
                "127.0.0.1",
                "localhost:*",
                "localhost",
                "[::1]:*",
                "[::1]",
            ],
            allowed_origins=[
                "http://127.0.0.1:*",
                "http://127.0.0.1",
                "http://localhost:*",
                "http://localhost",
                "http://[::1]:*",
                "http://[::1]",
            ],
        )
        if host in ("127.0.0.1", "localhost", "::1")
        else None
    )
    mcp_http_app = mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=transport_security,
        host=host,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(title="Specline", version="0.1.0", lifespan=lifespan)
    app.state.db = db
    app.state.mcp_server = mcp_server
    app.state.dist_dir = dist_dir

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8420",
            "http://127.0.0.1:8420",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": jsonable_encoder(_sanitize_json_value(exc.errors()))},
        )

    @app.exception_handler(NotFoundError)
    async def _not_found(_request: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(ConflictError)
    async def _conflict(_request: Request, exc: ConflictError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(sqlite3.OperationalError)
    async def _sqlite_operational_error(
        _request: Request, exc: sqlite3.OperationalError
    ) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": f"Database temporarily unavailable: {exc}"})

    # ------------------------------------------------------------------
    # Health
    # ------------------------------------------------------------------

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        db.ping()
        return {"status": "ok", "db_path": str(db.db_path)}

    # ------------------------------------------------------------------
    # Projects
    # ------------------------------------------------------------------

    @app.get("/api/projects")
    def list_projects(include_deleted: bool = False) -> list[dict[str, Any]]:
        return db.list_projects(include_deleted=include_deleted)

    @app.post("/api/projects", status_code=201)
    def create_project(payload: ProjectCreate) -> dict[str, Any]:
        return db.create_project(
            key=payload.key,
            name=payload.name,
            description=payload.description,
            color=payload.color,
        )

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: str) -> dict[str, Any]:
        return db.get_project(project_id)

    @app.patch("/api/projects/{project_id}")
    def update_project(project_id: str, payload: ProjectUpdate) -> dict[str, Any]:
        return db.update_project(
            project_id,
            name=payload.name,
            description=payload.description,
            color=payload.color,
        )

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: str) -> dict[str, Any]:
        return db.delete_project(project_id)

    @app.post("/api/projects/{project_id}/restore")
    def restore_project(project_id: str) -> dict[str, Any]:
        return db.restore_project(project_id)

    # ------------------------------------------------------------------
    # Specifications (SDD)
    # ------------------------------------------------------------------

    @app.get("/api/specs")
    def list_specs(
        project_id: str | None = None,
        status: SpecStatus | None = None,
        q: str | None = None,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        return db.list_specs(
            project_id=project_id, status=status, q=q, include_deleted=include_deleted
        )

    @app.post("/api/specs", status_code=201)
    def create_spec(payload: SpecCreate) -> dict[str, Any]:
        return db.create_spec(
            project_id=payload.project_id,
            title=payload.title,
            content=payload.content,
            status=payload.status,
        )

    @app.get("/api/specs/{spec_id}")
    def get_spec(spec_id: str) -> dict[str, Any]:
        return db.get_spec(spec_id)

    @app.patch("/api/specs/{spec_id}")
    def update_spec(spec_id: str, payload: SpecUpdate) -> dict[str, Any]:
        return db.update_spec(
            spec_id,
            title=payload.title,
            content=payload.content,
            status=payload.status,
            summary=payload.summary,
        )

    @app.delete("/api/specs/{spec_id}")
    def delete_spec(spec_id: str) -> dict[str, Any]:
        return db.delete_spec(spec_id)

    @app.post("/api/specs/{spec_id}/restore")
    def restore_spec(spec_id: str) -> dict[str, Any]:
        return db.restore_spec(spec_id)

    @app.get("/api/specs/{spec_id}/versions")
    def list_spec_versions(spec_id: str) -> list[dict[str, Any]]:
        return db.list_spec_versions(spec_id)

    @app.get("/api/specs/{spec_id}/export")
    def export_spec_markdown(spec_id: str) -> PlainTextResponse:
        spec = db.get_spec(spec_id)
        md = db.export_spec_markdown(spec_id)
        safe_key = re.sub(r"[^A-Za-z0-9_-]+", "", spec["project_key"]).lower() or "spec"
        filename = f"{safe_key}-spec-v{spec['current_version']}.md"
        return PlainTextResponse(
            content=md,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # ------------------------------------------------------------------
    # Issues
    # ------------------------------------------------------------------

    @app.get("/api/issues")
    def list_issues(
        project_id: str | None = None,
        status: IssueStatus | None = None,
        priority: IssuePriority | None = None,
        label_id: str | None = None,
        spec_id: str | None = None,
        cycle_id: str | None = None,
        milestone_id: str | None = None,
        parent_id: str | None = None,
        outdated_only: bool = False,
        q: str | None = None,
    ) -> list[dict[str, Any]]:
        return db.list_issues(
            project_id=project_id,
            status=status,
            priority=priority,
            label_id=label_id,
            spec_id=spec_id,
            cycle_id=cycle_id,
            milestone_id=milestone_id,
            parent_id=parent_id,
            outdated_only=outdated_only,
            q=q,
        )

    @app.post("/api/issues", status_code=201)
    def create_issue(payload: IssueCreate) -> dict[str, Any]:
        return db.create_issue(
            project_id=payload.project_id,
            title=payload.title,
            description=payload.description,
            status=payload.status,
            priority=payload.priority,
            parent_id=payload.parent_id,
            spec_id=payload.spec_id,
            spec_section=payload.spec_section,
            cycle_id=payload.cycle_id,
            milestone_id=payload.milestone_id,
            label_ids=payload.label_ids,
        )

    @app.get("/api/issues/{issue_id_or_key}")
    def get_issue(issue_id_or_key: str) -> dict[str, Any]:
        return db.get_issue(issue_id_or_key)

    @app.patch("/api/issues/{issue_id_or_key}")
    def update_issue(issue_id_or_key: str, payload: IssueUpdate) -> dict[str, Any]:
        fields = payload.model_fields_set
        return db.update_issue(
            issue_id_or_key,
            title=payload.title if "title" in fields else _UNSET,
            description=payload.description if "description" in fields else _UNSET,
            status=payload.status if "status" in fields else _UNSET,
            priority=payload.priority if "priority" in fields else _UNSET,
            position=payload.position if "position" in fields else _UNSET,
            parent_id=payload.parent_id if "parent_id" in fields else _UNSET,
            spec_id=payload.spec_id if "spec_id" in fields else _UNSET,
            spec_section=payload.spec_section if "spec_section" in fields else _UNSET,
            cycle_id=payload.cycle_id if "cycle_id" in fields else _UNSET,
            milestone_id=payload.milestone_id if "milestone_id" in fields else _UNSET,
            label_ids=payload.label_ids if "label_ids" in fields else _UNSET,
        )

    @app.post("/api/issues/{issue_id_or_key}/ack-spec")
    def acknowledge_spec_update(issue_id_or_key: str) -> dict[str, Any]:
        return db.acknowledge_spec_update(issue_id_or_key)

    @app.delete("/api/issues/{issue_id_or_key}")
    def delete_issue(issue_id_or_key: str) -> dict[str, Any]:
        return db.delete_issue(issue_id_or_key)

    @app.post("/api/issues/{issue_id_or_key}/restore")
    def restore_issue(issue_id_or_key: str) -> dict[str, Any]:
        return db.restore_issue(issue_id_or_key)

    # ------------------------------------------------------------------
    # Dependencies
    # ------------------------------------------------------------------

    @app.post("/api/dependencies", status_code=201)
    def add_dependency(payload: DependencyCreate) -> dict[str, Any]:
        return db.add_dependency(payload.blocker_id, payload.blocked_id)

    @app.delete("/api/dependencies")
    def remove_dependency(
        blocker_id: str = Query(...),
        blocked_id: str = Query(...),
    ) -> dict[str, Any]:
        return db.remove_dependency(blocker_id, blocked_id)

    # ------------------------------------------------------------------
    # Labels
    # ------------------------------------------------------------------

    @app.get("/api/labels")
    def list_labels() -> list[dict[str, Any]]:
        return db.list_labels()

    @app.post("/api/labels", status_code=201)
    def create_label(payload: LabelCreate) -> dict[str, Any]:
        return db.create_label(name=payload.name, color=payload.color)

    @app.delete("/api/labels/{label_id}")
    def delete_label(label_id: str) -> dict[str, Any]:
        return db.delete_label(label_id)

    # ------------------------------------------------------------------
    # Comments
    # ------------------------------------------------------------------

    @app.get("/api/comments")
    def list_comments(
        entity_type: str = Query(...),
        entity_id: str = Query(...),
    ) -> list[dict[str, Any]]:
        return db.list_comments(entity_type=entity_type, entity_id=entity_id)

    @app.post("/api/comments", status_code=201)
    def add_comment(payload: CommentCreate) -> dict[str, Any]:
        return db.add_comment(
            entity_type=payload.entity_type,
            entity_id=payload.entity_id,
            body=payload.body,
            author=payload.author,
        )

    # ------------------------------------------------------------------
    # Cycles
    # ------------------------------------------------------------------

    @app.get("/api/cycles")
    def list_cycles(project_id: str | None = None) -> list[dict[str, Any]]:
        return db.list_cycles(project_id=project_id)

    @app.post("/api/cycles", status_code=201)
    def create_cycle(payload: CycleCreate) -> dict[str, Any]:
        return db.create_cycle(
            project_id=payload.project_id,
            name=payload.name,
            description=payload.description,
            start_date=payload.start_date,
            end_date=payload.end_date,
            status=payload.status,
        )

    @app.patch("/api/cycles/{cycle_id}")
    def update_cycle(cycle_id: str, payload: CycleUpdate) -> dict[str, Any]:
        fields = payload.model_fields_set
        return db.update_cycle(
            cycle_id,
            name=payload.name if "name" in fields else _UNSET,
            description=payload.description if "description" in fields else _UNSET,
            start_date=payload.start_date if "start_date" in fields else _UNSET,
            end_date=payload.end_date if "end_date" in fields else _UNSET,
            status=payload.status if "status" in fields else _UNSET,
        )

    @app.delete("/api/cycles/{cycle_id}")
    def delete_cycle(cycle_id: str) -> dict[str, Any]:
        return db.delete_cycle(cycle_id)

    # ------------------------------------------------------------------
    # Milestones
    # ------------------------------------------------------------------

    @app.get("/api/milestones")
    def list_milestones(project_id: str | None = None) -> list[dict[str, Any]]:
        return db.list_milestones(project_id=project_id)

    @app.post("/api/milestones", status_code=201)
    def create_milestone(payload: MilestoneCreate) -> dict[str, Any]:
        return db.create_milestone(
            project_id=payload.project_id,
            name=payload.name,
            description=payload.description,
            target_date=payload.target_date,
        )

    @app.patch("/api/milestones/{milestone_id}")
    def update_milestone(milestone_id: str, payload: MilestoneUpdate) -> dict[str, Any]:
        fields = payload.model_fields_set
        return db.update_milestone(
            milestone_id,
            name=payload.name if "name" in fields else _UNSET,
            description=payload.description if "description" in fields else _UNSET,
            target_date=payload.target_date if "target_date" in fields else _UNSET,
        )

    @app.delete("/api/milestones/{milestone_id}")
    def delete_milestone(milestone_id: str) -> dict[str, Any]:
        return db.delete_milestone(milestone_id)

    # ------------------------------------------------------------------
    # Archive
    # ------------------------------------------------------------------

    @app.get("/api/archive")
    def list_archive() -> dict[str, list[dict[str, Any]]]:
        return db.list_archive()

    # ------------------------------------------------------------------
    # Streamable HTTP MCP (/mcp)
    # ------------------------------------------------------------------

    app.router.routes.append(_ExactPathASGIRoute("/mcp", mcp_http_app))

    # ------------------------------------------------------------------
    # PWA manifest, service worker, and built SPA static files
    # ------------------------------------------------------------------

    @app.api_route("/manifest.webmanifest", methods=["GET", "HEAD"], include_in_schema=False)
    def serve_manifest() -> FileResponse:
        file_path = _safe_dist_file(dist_dir, "manifest.webmanifest")
        if file_path is None:
            raise HTTPException(status_code=404, detail="Frontend not built: manifest missing")
        return FileResponse(
            file_path,
            media_type="application/manifest+json",
            headers={"Cache-Control": "no-cache"},
        )

    @app.api_route("/sw.js", methods=["GET", "HEAD"], include_in_schema=False)
    def serve_sw() -> FileResponse:
        file_path = _safe_dist_file(dist_dir, "sw.js")
        if file_path is None:
            raise HTTPException(status_code=404, detail="Frontend not built: sw.js missing")
        return FileResponse(
            file_path,
            media_type="application/javascript",
            headers={"Cache-Control": "no-cache"},
        )

    app.router.routes.append(_SpaFallbackRoute(dist_dir))

    return app
