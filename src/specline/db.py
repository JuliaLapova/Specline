"""SQLite (WAL) persistence layer for Specline."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import uuid
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from specline.models import (
    ACTIVE_ISSUE_STATUSES,
    CYCLE_STATUSES,
    ISSUE_PRIORITIES,
    ISSUE_STATUSES,
    SPEC_STATUSES,
    VERSIONED_SPEC_STATUSES,
)

IMMUTABLE_SPEC_VERSION_STATUSES: frozenset[str] = frozenset({"approved", "in_progress", "done"})
_PROJECT_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{1,9}$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _normalize_iso_date(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _ISO_DATE_RE.match(cleaned):
        raise ConflictError(f"{field} must be in YYYY-MM-DD format")
    try:
        date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ConflictError(f"Invalid {field}: {cleaned}") from exc
    return cleaned


class NotFoundError(LookupError):
    """Raised when a requested entity does not exist."""


class ConflictError(ValueError):
    """Raised on uniqueness, cycle, or domain-rule violations."""


_UNSET = object()


def _utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _new_id() -> str:
    return str(uuid.uuid4())


def _require_non_empty(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ConflictError(f"{field_name} cannot be empty")
    return cleaned


def _py_contains(haystack: str | None, needle: str | None) -> int:
    if haystack is None or needle is None:
        return 0
    return 1 if needle.casefold() in haystack.casefold() else 0


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#6366f1',
    issue_counter INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS specs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    content TEXT NOT NULL DEFAULT '',
    current_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS spec_versions (
    id TEXT PRIMARY KEY,
    spec_id TEXT NOT NULL REFERENCES specs(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(spec_id, version)
);

CREATE TABLE IF NOT EXISTS cycles (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    start_date TEXT,
    end_date TEXT,
    status TEXT NOT NULL DEFAULT 'upcoming',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS milestones (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    target_date TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS issues (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'todo',
    priority TEXT NOT NULL DEFAULT 'no_priority',
    position REAL NOT NULL DEFAULT 1000.0,
    parent_id TEXT REFERENCES issues(id) ON DELETE SET NULL,
    spec_id TEXT REFERENCES specs(id) ON DELETE SET NULL,
    spec_section TEXT,
    spec_version_synced INTEGER,
    cycle_id TEXT REFERENCES cycles(id) ON DELETE SET NULL,
    milestone_id TEXT REFERENCES milestones(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS issue_dependencies (
    blocker_id TEXT NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
    blocked_id TEXT NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    PRIMARY KEY (blocker_id, blocked_id),
    CHECK (blocker_id != blocked_id)
);

CREATE TABLE IF NOT EXISTS labels (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL DEFAULT '#8b5cf6',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS issue_labels (
    issue_id TEXT NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
    label_id TEXT NOT NULL REFERENCES labels(id) ON DELETE CASCADE,
    PRIMARY KEY (issue_id, label_id)
);

CREATE TABLE IF NOT EXISTS comments (
    id TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL CHECK (entity_type IN ('issue', 'spec')),
    entity_id TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT 'user',
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_specs_project ON specs(project_id, deleted_at);
CREATE INDEX IF NOT EXISTS idx_issues_project_status ON issues(project_id, status, deleted_at);
CREATE INDEX IF NOT EXISTS idx_issues_spec ON issues(spec_id, deleted_at);
CREATE INDEX IF NOT EXISTS idx_issues_parent ON issues(parent_id, deleted_at);
CREATE INDEX IF NOT EXISTS idx_comments_entity ON comments(entity_type, entity_id);
"""


class Database:
    """Thread/process-safe SQLite store configured with WAL and busy_timeout."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.create_function("py_contains", 2, _py_contains)
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN DEFERRED")
            yield conn
            if conn.in_transaction:
                conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def ping(self) -> None:
        with self.read() as conn:
            conn.execute("SELECT 1 FROM projects LIMIT 1").fetchone()

    def init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA_SQL)
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Projects
    # ------------------------------------------------------------------

    def list_projects(self, *, include_deleted: bool = False) -> list[dict[str, Any]]:
        where = "" if include_deleted else "WHERE p.deleted_at IS NULL"
        sql = f"""
            SELECT p.*,
                (SELECT COUNT(*) FROM specs s WHERE s.project_id = p.id AND s.deleted_at IS NULL) AS spec_count,
                (SELECT COUNT(*) FROM issues i WHERE i.project_id = p.id AND i.deleted_at IS NULL) AS issue_count
            FROM projects p
            {where}
            ORDER BY p.created_at ASC
        """
        with self.read() as conn:
            return [dict(row) for row in conn.execute(sql).fetchall()]

    def get_project(self, project_id: str, *, include_deleted: bool = False) -> dict[str, Any]:
        cond = "id = ?" if include_deleted else "id = ? AND deleted_at IS NULL"
        with self.read() as conn:
            row = conn.execute(f"SELECT * FROM projects WHERE {cond}", (project_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Project not found: {project_id}")
            return dict(row)

    def create_project(
        self,
        *,
        key: str,
        name: str,
        description: str = "",
        color: str = "#6366f1",
    ) -> dict[str, Any]:
        raw_key = key.strip()
        if not _PROJECT_KEY_RE.match(raw_key):
            raise ConflictError(
                "Project key must be 2-10 ASCII alphanumeric characters starting with a letter"
            )
        norm_key = raw_key.upper()
        clean_name = _require_non_empty(name, "Project name")
        now = _utc_now()
        project_id = _new_id()
        try:
            with self.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO projects (id, key, name, description, color, issue_counter, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (project_id, norm_key, clean_name, description, color, now, now),
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Project with key '{norm_key}' already exists") from exc
        return self.get_project(project_id)

    def update_project(
        self,
        project_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        color: str | None = None,
    ) -> dict[str, Any]:
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM projects WHERE id = ? AND deleted_at IS NULL", (project_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Project not found: {project_id}")
            new_name = _require_non_empty(name, "Project name") if name is not None else row["name"]
            now = _utc_now()
            conn.execute(
                """
                UPDATE projects
                SET name = ?, description = ?, color = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_name,
                    description if description is not None else row["description"],
                    color if color is not None else row["color"],
                    now,
                    project_id,
                ),
            )
        return self.get_project(project_id)

    def delete_project(self, project_id: str) -> dict[str, Any]:
        now = _utc_now()
        with self.transaction() as conn:
            cur = conn.execute(
                "UPDATE projects SET deleted_at = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
                (now, now, project_id),
            )
            if cur.rowcount == 0:
                raise NotFoundError(f"Project not found: {project_id}")
        return self.get_project(project_id, include_deleted=True)

    def restore_project(self, project_id: str) -> dict[str, Any]:
        now = _utc_now()
        with self.transaction() as conn:
            cur = conn.execute(
                "UPDATE projects SET deleted_at = NULL, updated_at = ? WHERE id = ? AND deleted_at IS NOT NULL",
                (now, project_id),
            )
            if cur.rowcount == 0:
                raise NotFoundError(f"Archived project not found: {project_id}")
        return self.get_project(project_id)

    # ------------------------------------------------------------------
    # Specifications (SDD) & Versioning
    # ------------------------------------------------------------------

    def _enrich_spec(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        spec = dict(row)
        counts = conn.execute(
            """
            SELECT
                COUNT(*) AS linked_issues_count,
                SUM(
                    CASE
                        WHEN status IN ('backlog', 'todo', 'in_progress', 'in_review')
                         AND spec_version_synced IS NOT NULL
                         AND spec_version_synced < ?
                        THEN 1 ELSE 0
                    END
                ) AS outdated_issues_count
            FROM issues
            WHERE spec_id = ? AND deleted_at IS NULL
            """,
            (spec["current_version"], spec["id"]),
        ).fetchone()
        spec["linked_issues_count"] = int(counts["linked_issues_count"] or 0)
        spec["outdated_issues_count"] = (
            0 if spec.get("deleted_at") is not None else int(counts["outdated_issues_count"] or 0)
        )
        return spec

    def list_specs(
        self,
        *,
        project_id: str | None = None,
        status: str | None = None,
        q: str | None = None,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_deleted:
            clauses.append("s.deleted_at IS NULL AND p.deleted_at IS NULL")
        if project_id:
            clauses.append("s.project_id = ?")
            params.append(project_id)
        if status is not None:
            if status not in SPEC_STATUSES:
                raise ConflictError(f"Invalid spec status: {status}")
            clauses.append("s.status = ?")
            params.append(status)
        if q:
            term = q.strip()
            if term:
                clauses.append("(py_contains(s.title, ?) OR py_contains(s.content, ?))")
                params.extend([term, term])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT s.*, p.key AS project_key, p.name AS project_name
            FROM specs s
            JOIN projects p ON p.id = s.project_id
            {where}
            ORDER BY s.updated_at DESC
        """
        with self.read() as conn:
            return [self._enrich_spec(conn, row) for row in conn.execute(sql, params).fetchall()]

    def get_spec(self, spec_id: str, *, include_deleted: bool = False) -> dict[str, Any]:
        cond = "s.id = ?" if include_deleted else "s.id = ? AND s.deleted_at IS NULL AND p.deleted_at IS NULL"
        sql = f"""
            SELECT s.*, p.key AS project_key, p.name AS project_name
            FROM specs s
            JOIN projects p ON p.id = s.project_id
            WHERE {cond}
        """
        with self.read() as conn:
            row = conn.execute(sql, (spec_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Spec not found: {spec_id}")
            return self._enrich_spec(conn, row)

    def create_spec(
        self,
        *,
        project_id: str,
        title: str,
        content: str = "",
        status: str = "draft",
    ) -> dict[str, Any]:
        if status not in SPEC_STATUSES:
            raise ConflictError(f"Invalid spec status: {status}")
        clean_title = _require_non_empty(title, "Spec title")
        now = _utc_now()
        spec_id = _new_id()
        with self.transaction() as conn:
            proj = conn.execute(
                "SELECT id FROM projects WHERE id = ? AND deleted_at IS NULL", (project_id,)
            ).fetchone()
            if proj is None:
                raise NotFoundError(f"Project not found: {project_id}")
            conn.execute(
                """
                INSERT INTO specs (id, project_id, title, status, content, current_version, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (spec_id, project_id, clean_title, status, content, now, now),
            )
            conn.execute(
                """
                INSERT INTO spec_versions (id, spec_id, version, title, content, status, summary, created_at)
                VALUES (?, ?, 1, ?, ?, ?, ?, ?)
                """,
                (_new_id(), spec_id, clean_title, content, status, "Initial version", now),
            )
        return self.get_spec(spec_id)

    def update_spec(
        self,
        spec_id: str,
        *,
        title: str | None = None,
        content: str | None = None,
        status: str | None = None,
        summary: str | None = None,
    ) -> dict[str, Any]:
        if status is not None and status not in SPEC_STATUSES:
            raise ConflictError(f"Invalid spec status: {status}")
        now = _utc_now()
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT s.*
                FROM specs s
                JOIN projects p ON p.id = s.project_id
                WHERE s.id = ? AND s.deleted_at IS NULL AND p.deleted_at IS NULL
                """,
                (spec_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Spec not found: {spec_id}")

            new_title = _require_non_empty(title, "Spec title") if title is not None else row["title"]
            new_content = content if content is not None else row["content"]
            new_status = status if status is not None else row["status"]
            current_version = int(row["current_version"])
            text_changed = (new_title != row["title"]) or (new_content != row["content"])

            ver_row = conn.execute(
                "SELECT status FROM spec_versions WHERE spec_id = ? AND version = ?",
                (spec_id, current_version),
            ).fetchone()
            snapshot_immutable = bool(
                ver_row is not None and ver_row["status"] in IMMUTABLE_SPEC_VERSION_STATUSES
            )
            has_linked_active_issues = (
                conn.execute(
                    """
                    SELECT 1 FROM issues
                    WHERE spec_id = ? AND deleted_at IS NULL
                      AND status IN ('backlog', 'todo', 'in_progress', 'in_review')
                    LIMIT 1
                    """,
                    (spec_id,),
                ).fetchone()
                is not None
            )

            # Editing an Approved/In Progress spec (or any spec whose latest snapshot was already
            # locked at approved/in_progress/done, or that already has linked active issues)
            # preserves version history by recording a new immutable snapshot and incrementing
            # current_version so linked active issues get flagged spec_outdated.
            if text_changed and (
                row["status"] in VERSIONED_SPEC_STATUSES
                or new_status in VERSIONED_SPEC_STATUSES
                or snapshot_immutable
                or has_linked_active_issues
            ):
                next_version = current_version + 1
                conn.execute(
                    """
                    UPDATE specs
                    SET title = ?, content = ?, status = ?, current_version = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_title, new_content, new_status, next_version, now, spec_id),
                )
                conn.execute(
                    """
                    INSERT INTO spec_versions (id, spec_id, version, title, content, status, summary, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        _new_id(),
                        spec_id,
                        next_version,
                        new_title,
                        new_content,
                        new_status,
                        summary or f"Updated to v{next_version}",
                        now,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE specs
                    SET title = ?, content = ?, status = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_title, new_content, new_status, now, spec_id),
                )
                if not snapshot_immutable:
                    conn.execute(
                        """
                        UPDATE spec_versions
                        SET title = ?, content = ?, status = ?
                        WHERE spec_id = ? AND version = ?
                        """,
                        (new_title, new_content, new_status, spec_id, current_version),
                    )
        return self.get_spec(spec_id)

    def delete_spec(self, spec_id: str) -> dict[str, Any]:
        now = _utc_now()
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT s.id
                FROM specs s
                JOIN projects p ON p.id = s.project_id
                WHERE s.id = ? AND s.deleted_at IS NULL AND p.deleted_at IS NULL
                """,
                (spec_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Spec not found: {spec_id}")
            conn.execute(
                "UPDATE specs SET deleted_at = ?, updated_at = ? WHERE id = ?",
                (now, now, spec_id),
            )
        return self.get_spec(spec_id, include_deleted=True)

    def restore_spec(self, spec_id: str) -> dict[str, Any]:
        now = _utc_now()
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT s.id, p.deleted_at AS project_deleted_at
                FROM specs s
                JOIN projects p ON p.id = s.project_id
                WHERE s.id = ? AND s.deleted_at IS NOT NULL
                """,
                (spec_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Archived spec not found: {spec_id}")
            if row["project_deleted_at"] is not None:
                raise ConflictError("Restore the project first before restoring this specification")
            conn.execute(
                "UPDATE specs SET deleted_at = NULL, updated_at = ? WHERE id = ?",
                (now, spec_id),
            )
        return self.get_spec(spec_id)

    def list_spec_versions(self, spec_id: str) -> list[dict[str, Any]]:
        # Ensure spec and its project are active
        self.get_spec(spec_id)
        with self.read() as conn:
            rows = conn.execute(
                "SELECT * FROM spec_versions WHERE spec_id = ? ORDER BY version DESC",
                (spec_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def export_spec_markdown(self, spec_id: str) -> str:
        spec = self.get_spec(spec_id)
        yaml_title = json.dumps(spec["title"], ensure_ascii=False)
        yaml_project = json.dumps(f"{spec['project_key']} ({spec['project_name']})", ensure_ascii=False)
        header = (
            f"---\n"
            f"title: {yaml_title}\n"
            f"project: {yaml_project}\n"
            f"status: {spec['status']}\n"
            f"version: v{spec['current_version']}\n"
            f"updated_at: {spec['updated_at']}\n"
            f"---\n\n"
            f"# {spec['title']}\n\n"
        )
        body = spec["content"].rstrip()
        return f"{header}{body}\n" if body else header

    # ------------------------------------------------------------------
    # Issues, Sub-issues, Dependencies & Spec Outdated Tracking
    # ------------------------------------------------------------------

    def _hydrate_issues(
        self, conn: sqlite3.Connection, rows: list[sqlite3.Row]
    ) -> list[dict[str, Any]]:
        if not rows:
            return []
        issue_ids = [r["id"] for r in rows]
        placeholders = ",".join("?" for _ in issue_ids)

        labels_by_issue: dict[str, list[dict[str, Any]]] = {iid: [] for iid in issue_ids}
        for lrow in conn.execute(
            f"""
            SELECT il.issue_id, l.id, l.name, l.color
            FROM issue_labels il
            JOIN labels l ON l.id = il.label_id
            WHERE il.issue_id IN ({placeholders})
            ORDER BY l.name ASC
            """,
            issue_ids,
        ).fetchall():
            labels_by_issue[lrow["issue_id"]].append(
                {"id": lrow["id"], "name": lrow["name"], "color": lrow["color"]}
            )

        blocks_by_issue: dict[str, list[dict[str, Any]]] = {iid: [] for iid in issue_ids}
        blocked_by_issue: dict[str, list[dict[str, Any]]] = {iid: [] for iid in issue_ids}
        for drow in conn.execute(
            f"""
            SELECT d.blocker_id, d.blocked_id,
                   i1.key AS blocker_key, i1.title AS blocker_title, i1.status AS blocker_status,
                   i2.key AS blocked_key, i2.title AS blocked_title, i2.status AS blocked_status
            FROM issue_dependencies d
            JOIN issues i1 ON i1.id = d.blocker_id AND i1.deleted_at IS NULL
            JOIN projects p1 ON p1.id = i1.project_id AND p1.deleted_at IS NULL
            JOIN issues i2 ON i2.id = d.blocked_id AND i2.deleted_at IS NULL
            JOIN projects p2 ON p2.id = i2.project_id AND p2.deleted_at IS NULL
            WHERE d.blocker_id IN ({placeholders}) OR d.blocked_id IN ({placeholders})
            """,
            issue_ids + issue_ids,
        ).fetchall():
            if drow["blocker_id"] in blocks_by_issue:
                blocks_by_issue[drow["blocker_id"]].append(
                    {
                        "id": drow["blocked_id"],
                        "key": drow["blocked_key"],
                        "title": drow["blocked_title"],
                        "status": drow["blocked_status"],
                    }
                )
            if drow["blocked_id"] in blocked_by_issue:
                blocked_by_issue[drow["blocked_id"]].append(
                    {
                        "id": drow["blocker_id"],
                        "key": drow["blocker_key"],
                        "title": drow["blocker_title"],
                        "status": drow["blocker_status"],
                    }
                )

        sub_counts: dict[str, tuple[int, int]] = {iid: (0, 0) for iid in issue_ids}
        for srow in conn.execute(
            f"""
            SELECT parent_id,
                   COUNT(*) AS total,
                   SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS done_cnt
            FROM issues
            WHERE parent_id IN ({placeholders}) AND deleted_at IS NULL
            GROUP BY parent_id
            """,
            issue_ids,
        ).fetchall():
            sub_counts[srow["parent_id"]] = (int(srow["total"]), int(srow["done_cnt"] or 0))

        comment_counts: dict[str, int] = {iid: 0 for iid in issue_ids}
        for crow in conn.execute(
            f"""
            SELECT entity_id, COUNT(*) AS cnt
            FROM comments
            WHERE entity_type = 'issue' AND entity_id IN ({placeholders})
            GROUP BY entity_id
            """,
            issue_ids,
        ).fetchall():
            comment_counts[crow["entity_id"]] = int(crow["cnt"])

        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            spec_ver = item.get("spec_current_version")
            spec_deleted = item.pop("spec_deleted_at", None)
            synced_ver = item.get("spec_version_synced")
            outdated = bool(
                item["spec_id"] is not None
                and spec_deleted is None
                and item["status"] in ACTIVE_ISSUE_STATUSES
                and synced_ver is not None
                and spec_ver is not None
                and int(spec_ver) > int(synced_ver)
            )
            item["spec_outdated"] = outdated
            item["labels"] = labels_by_issue[item["id"]]
            item["blocks"] = blocks_by_issue[item["id"]]
            item["blocked_by"] = blocked_by_issue[item["id"]]
            total_sub, done_sub = sub_counts[item["id"]]
            item["sub_issues_count"] = total_sub
            item["sub_issues_done_count"] = done_sub
            item["comments_count"] = comment_counts[item["id"]]
            result.append(item)
        return result

    def _issue_select_sql(self) -> str:
        return """
            SELECT i.*,
                   p.key AS project_key,
                   p.name AS project_name,
                   s.title AS spec_title,
                   s.status AS spec_status,
                   s.current_version AS spec_current_version,
                   s.deleted_at AS spec_deleted_at,
                   c.name AS cycle_name,
                   m.name AS milestone_name,
                   par.key AS parent_key
            FROM issues i
            JOIN projects p ON p.id = i.project_id
            LEFT JOIN specs s ON s.id = i.spec_id
            LEFT JOIN cycles c ON c.id = i.cycle_id
            LEFT JOIN milestones m ON m.id = i.milestone_id
            LEFT JOIN issues par ON par.id = i.parent_id
        """

    def list_issues(
        self,
        *,
        project_id: str | None = None,
        status: str | None = None,
        priority: str | None = None,
        label_id: str | None = None,
        spec_id: str | None = None,
        cycle_id: str | None = None,
        milestone_id: str | None = None,
        parent_id: str | None = None,
        outdated_only: bool = False,
        q: str | None = None,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_deleted:
            clauses.append("i.deleted_at IS NULL AND p.deleted_at IS NULL")
        if project_id:
            clauses.append("i.project_id = ?")
            params.append(project_id)
        if status is not None:
            if status not in ISSUE_STATUSES:
                raise ConflictError(f"Invalid issue status: {status}")
            clauses.append("i.status = ?")
            params.append(status)
        if priority is not None:
            if priority not in ISSUE_PRIORITIES:
                raise ConflictError(f"Invalid issue priority: {priority}")
            clauses.append("i.priority = ?")
            params.append(priority)
        if spec_id:
            clauses.append("i.spec_id = ?")
            params.append(spec_id)
        if cycle_id:
            clauses.append("i.cycle_id = ?")
            params.append(cycle_id)
        if milestone_id:
            clauses.append("i.milestone_id = ?")
            params.append(milestone_id)
        if parent_id:
            clauses.append("i.parent_id = ?")
            params.append(parent_id)
        if label_id:
            clauses.append(
                "EXISTS (SELECT 1 FROM issue_labels il WHERE il.issue_id = i.id AND il.label_id = ?)"
            )
            params.append(label_id)
        if outdated_only:
            clauses.append(
                """
                i.spec_id IS NOT NULL
                AND s.deleted_at IS NULL
                AND i.status IN ('backlog', 'todo', 'in_progress', 'in_review')
                AND i.spec_version_synced IS NOT NULL
                AND s.current_version > i.spec_version_synced
                """
            )
        if q:
            term = q.strip()
            if term:
                clauses.append(
                    "(py_contains(i.key, ?) OR py_contains(i.title, ?) OR py_contains(i.description, ?))"
                )
                params.extend([term, term, term])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"{self._issue_select_sql()} {where} ORDER BY i.position ASC, i.created_at ASC"
        with self.read() as conn:
            rows = conn.execute(sql, params).fetchall()
            return self._hydrate_issues(conn, rows)

    def get_issue(self, issue_id_or_key: str, *, include_deleted: bool = False) -> dict[str, Any]:
        cond = (
            "(i.id = ? OR UPPER(i.key) = UPPER(?))"
            if include_deleted
            else "(i.id = ? OR UPPER(i.key) = UPPER(?)) AND i.deleted_at IS NULL AND p.deleted_at IS NULL"
        )
        sql = f"{self._issue_select_sql()} WHERE {cond}"
        with self.read() as conn:
            row = conn.execute(sql, (issue_id_or_key, issue_id_or_key)).fetchone()
            if row is None:
                raise NotFoundError(f"Issue not found: {issue_id_or_key}")
            issue = self._hydrate_issues(conn, [row])[0]
            sub_rows = conn.execute(
                f"{self._issue_select_sql()} WHERE i.parent_id = ? AND i.deleted_at IS NULL AND p.deleted_at IS NULL ORDER BY i.position ASC, i.created_at ASC",
                (issue["id"],),
            ).fetchall()
            issue["sub_issues"] = self._hydrate_issues(conn, sub_rows)
            return issue

    def _validate_issue_links(
        self,
        conn: sqlite3.Connection,
        *,
        project_id: str,
        issue_id: str | None,
        parent_id: str | None,
        spec_id: str | None,
        cycle_id: str | None,
        milestone_id: str | None,
    ) -> int | None:
        if parent_id is not None:
            if issue_id is not None and parent_id == issue_id:
                raise ConflictError("Issue cannot be its own parent")
            prow = conn.execute(
                "SELECT id, project_id, parent_id FROM issues WHERE id = ? AND deleted_at IS NULL",
                (parent_id,),
            ).fetchone()
            if prow is None:
                raise NotFoundError(f"Parent issue not found: {parent_id}")
            if prow["project_id"] != project_id:
                raise ConflictError("Parent issue must belong to the same project")
            # Guard against ancestor cycles
            if issue_id is not None:
                cursor_parent = prow["parent_id"]
                while cursor_parent is not None:
                    if cursor_parent == issue_id:
                        raise ConflictError("Parent relation would create a cycle")
                    anc = conn.execute(
                        "SELECT parent_id FROM issues WHERE id = ?", (cursor_parent,)
                    ).fetchone()
                    cursor_parent = anc["parent_id"] if anc else None

        spec_version: int | None = None
        if spec_id is not None:
            srow = conn.execute(
                "SELECT id, project_id, current_version FROM specs WHERE id = ? AND deleted_at IS NULL",
                (spec_id,),
            ).fetchone()
            if srow is None:
                raise NotFoundError(f"Spec not found: {spec_id}")
            if srow["project_id"] != project_id:
                raise ConflictError("Spec must belong to the same project")
            spec_version = int(srow["current_version"])

        if cycle_id is not None:
            crow = conn.execute(
                "SELECT id, project_id FROM cycles WHERE id = ?", (cycle_id,)
            ).fetchone()
            if crow is None:
                raise NotFoundError(f"Cycle not found: {cycle_id}")
            if crow["project_id"] != project_id:
                raise ConflictError("Cycle must belong to the same project")

        if milestone_id is not None:
            mrow = conn.execute(
                "SELECT id, project_id FROM milestones WHERE id = ?", (milestone_id,)
            ).fetchone()
            if mrow is None:
                raise NotFoundError(f"Milestone not found: {milestone_id}")
            if mrow["project_id"] != project_id:
                raise ConflictError("Milestone must belong to the same project")

        return spec_version

    def create_issue(
        self,
        *,
        project_id: str,
        title: str,
        description: str = "",
        status: str = "todo",
        priority: str = "no_priority",
        parent_id: str | None = None,
        spec_id: str | None = None,
        spec_section: str | None = None,
        cycle_id: str | None = None,
        milestone_id: str | None = None,
        label_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        if status not in ISSUE_STATUSES:
            raise ConflictError(f"Invalid issue status: {status}")
        if priority not in ISSUE_PRIORITIES:
            raise ConflictError(f"Invalid issue priority: {priority}")
        clean_title = _require_non_empty(title, "Issue title")
        now = _utc_now()
        issue_id = _new_id()
        with self.transaction() as conn:
            proj = conn.execute(
                "SELECT id, key, issue_counter FROM projects WHERE id = ? AND deleted_at IS NULL",
                (project_id,),
            ).fetchone()
            if proj is None:
                raise NotFoundError(f"Project not found: {project_id}")
            spec_ver = self._validate_issue_links(
                conn,
                project_id=project_id,
                issue_id=None,
                parent_id=parent_id,
                spec_id=spec_id,
                cycle_id=cycle_id,
                milestone_id=milestone_id,
            )
            next_num = int(proj["issue_counter"]) + 1
            issue_key = f"{proj['key']}-{next_num}"
            conn.execute(
                "UPDATE projects SET issue_counter = ?, updated_at = ? WHERE id = ?",
                (next_num, now, project_id),
            )
            max_pos = conn.execute(
                "SELECT COALESCE(MAX(position), 0.0) AS mp FROM issues WHERE project_id = ? AND status = ? AND deleted_at IS NULL",
                (project_id, status),
            ).fetchone()["mp"]
            position = float(max_pos) + 1000.0
            conn.execute(
                """
                INSERT INTO issues (
                    id, project_id, key, title, description, status, priority, position,
                    parent_id, spec_id, spec_section, spec_version_synced,
                    cycle_id, milestone_id, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    issue_id,
                    project_id,
                    issue_key,
                    clean_title,
                    description,
                    status,
                    priority,
                    position,
                    parent_id,
                    spec_id,
                    spec_section if spec_id is not None else None,
                    spec_ver,
                    cycle_id,
                    milestone_id,
                    now,
                    now,
                ),
            )
            if label_ids:
                self._set_issue_labels(conn, issue_id, label_ids)
        return self.get_issue(issue_id)

    def _set_issue_labels(
        self, conn: sqlite3.Connection, issue_id: str, label_ids: list[str]
    ) -> None:
        conn.execute("DELETE FROM issue_labels WHERE issue_id = ?", (issue_id,))
        for lid in dict.fromkeys(label_ids):
            exists = conn.execute("SELECT 1 FROM labels WHERE id = ?", (lid,)).fetchone()
            if exists is None:
                raise NotFoundError(f"Label not found: {lid}")
            conn.execute(
                "INSERT INTO issue_labels (issue_id, label_id) VALUES (?, ?)",
                (issue_id, lid),
            )

    def update_issue(
        self,
        issue_id_or_key: str,
        *,
        title: Any = _UNSET,
        description: Any = _UNSET,
        status: Any = _UNSET,
        priority: Any = _UNSET,
        position: Any = _UNSET,
        parent_id: Any = _UNSET,
        spec_id: Any = _UNSET,
        spec_section: Any = _UNSET,
        cycle_id: Any = _UNSET,
        milestone_id: Any = _UNSET,
        label_ids: Any = _UNSET,
    ) -> dict[str, Any]:
        now = _utc_now()
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT i.*
                FROM issues i
                JOIN projects p ON p.id = i.project_id
                WHERE (i.id = ? OR UPPER(i.key) = UPPER(?))
                  AND i.deleted_at IS NULL
                  AND p.deleted_at IS NULL
                """,
                (issue_id_or_key, issue_id_or_key),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Issue not found: {issue_id_or_key}")
            issue_id = row["id"]

            new_title = (
                _require_non_empty(title, "Issue title")
                if title is not _UNSET and title is not None
                else row["title"]
            )
            new_desc = description if description is not _UNSET and description is not None else row["description"]
            new_status = status if status is not _UNSET and status is not None else row["status"]
            new_priority = priority if priority is not _UNSET and priority is not None else row["priority"]
            if new_status not in ISSUE_STATUSES:
                raise ConflictError(f"Invalid issue status: {new_status}")
            if new_priority not in ISSUE_PRIORITIES:
                raise ConflictError(f"Invalid issue priority: {new_priority}")

            new_parent = row["parent_id"] if parent_id is _UNSET else parent_id
            new_spec = row["spec_id"] if spec_id is _UNSET else spec_id
            new_spec_section = row["spec_section"] if spec_section is _UNSET else spec_section
            new_cycle = row["cycle_id"] if cycle_id is _UNSET else cycle_id
            new_milestone = row["milestone_id"] if milestone_id is _UNSET else milestone_id

            # Only validate links that actually changed so soft-deleting a spec or parent
            # does not block editing other fields (like status/title/priority) on linked issues.
            spec_ver = self._validate_issue_links(
                conn,
                project_id=row["project_id"],
                issue_id=issue_id,
                parent_id=new_parent if new_parent != row["parent_id"] else None,
                spec_id=new_spec if new_spec != row["spec_id"] else None,
                cycle_id=new_cycle if new_cycle != row["cycle_id"] else None,
                milestone_id=new_milestone if new_milestone != row["milestone_id"] else None,
            )

            # Preserve spec_version_synced unless the linked spec itself changed!
            if new_spec is None:
                new_spec_synced = None
                new_spec_section = None
            elif new_spec != row["spec_id"]:
                new_spec_synced = spec_ver
            else:
                new_spec_synced = row["spec_version_synced"]

            if position is not _UNSET and position is not None:
                new_position = float(position)
                if not math.isfinite(new_position):
                    raise ConflictError("Position must be a finite number")
            elif new_status != row["status"]:
                max_pos = conn.execute(
                    "SELECT COALESCE(MAX(position), 0.0) AS mp FROM issues WHERE project_id = ? AND status = ? AND deleted_at IS NULL AND id != ?",
                    (row["project_id"], new_status, issue_id),
                ).fetchone()["mp"]
                new_position = float(max_pos) + 1000.0
            else:
                new_position = float(row["position"])

            conn.execute(
                """
                UPDATE issues
                SET title = ?, description = ?, status = ?, priority = ?, position = ?,
                    parent_id = ?, spec_id = ?, spec_section = ?, spec_version_synced = ?,
                    cycle_id = ?, milestone_id = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_title,
                    new_desc,
                    new_status,
                    new_priority,
                    new_position,
                    new_parent,
                    new_spec,
                    new_spec_section,
                    new_spec_synced,
                    new_cycle,
                    new_milestone,
                    now,
                    issue_id,
                ),
            )
            if label_ids is not _UNSET and label_ids is not None:
                self._set_issue_labels(conn, issue_id, label_ids)
        return self.get_issue(issue_id)

    def acknowledge_spec_update(self, issue_id_or_key: str) -> dict[str, Any]:
        """Explicitly mark an issue as synced with its spec's current version."""
        now = _utc_now()
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT i.id, i.spec_id
                FROM issues i
                JOIN projects p ON p.id = i.project_id
                WHERE (i.id = ? OR UPPER(i.key) = UPPER(?))
                  AND i.deleted_at IS NULL
                  AND p.deleted_at IS NULL
                """,
                (issue_id_or_key, issue_id_or_key),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Issue not found: {issue_id_or_key}")
            if row["spec_id"] is None:
                raise ConflictError("Issue is not linked to any specification")
            srow = conn.execute(
                "SELECT current_version FROM specs WHERE id = ? AND deleted_at IS NULL",
                (row["spec_id"],),
            ).fetchone()
            if srow is None:
                raise NotFoundError(f"Linked spec not found: {row['spec_id']}")
            conn.execute(
                "UPDATE issues SET spec_version_synced = ?, updated_at = ? WHERE id = ?",
                (int(srow["current_version"]), now, row["id"]),
            )
            issue_id = row["id"]
        return self.get_issue(issue_id)

    def delete_issue(self, issue_id_or_key: str) -> dict[str, Any]:
        now = _utc_now()
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT i.id
                FROM issues i
                JOIN projects p ON p.id = i.project_id
                WHERE (i.id = ? OR UPPER(i.key) = UPPER(?))
                  AND i.deleted_at IS NULL
                  AND p.deleted_at IS NULL
                """,
                (issue_id_or_key, issue_id_or_key),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Issue not found: {issue_id_or_key}")
            conn.execute(
                "UPDATE issues SET deleted_at = ?, updated_at = ? WHERE id = ?",
                (now, now, row["id"]),
            )
            issue_id = row["id"]
        return self.get_issue(issue_id, include_deleted=True)

    def restore_issue(self, issue_id_or_key: str) -> dict[str, Any]:
        now = _utc_now()
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT i.id, p.deleted_at AS project_deleted_at
                FROM issues i
                JOIN projects p ON p.id = i.project_id
                WHERE (i.id = ? OR UPPER(i.key) = UPPER(?))
                  AND i.deleted_at IS NOT NULL
                """,
                (issue_id_or_key, issue_id_or_key),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Archived issue not found: {issue_id_or_key}")
            if row["project_deleted_at"] is not None:
                raise ConflictError("Restore the project first before restoring this issue")
            conn.execute(
                "UPDATE issues SET deleted_at = NULL, updated_at = ? WHERE id = ?",
                (now, row["id"]),
            )
            issue_id = row["id"]
        return self.get_issue(issue_id)

    # ------------------------------------------------------------------
    # Dependencies (blocks / blocked by) with cycle guard
    # ------------------------------------------------------------------

    def add_dependency(self, blocker_id: str, blocked_id: str) -> dict[str, Any]:
        if blocker_id == blocked_id:
            raise ConflictError("An issue cannot block itself")
        now = _utc_now()
        with self.transaction() as conn:
            for iid in (blocker_id, blocked_id):
                if (
                    conn.execute(
                        """
                        SELECT 1
                        FROM issues i
                        JOIN projects p ON p.id = i.project_id
                        WHERE i.id = ? AND i.deleted_at IS NULL AND p.deleted_at IS NULL
                        """,
                        (iid,),
                    ).fetchone()
                    is None
                ):
                    raise NotFoundError(f"Issue not found: {iid}")
            # Traverse all dependency edges (including soft-deleted issues) so a cycle
            # cannot be introduced via archive + restore.
            visited: set[str] = {blocked_id}
            queue: deque[str] = deque([blocked_id])
            while queue:
                curr = queue.popleft()
                for nxt in conn.execute(
                    "SELECT blocked_id FROM issue_dependencies WHERE blocker_id = ?",
                    (curr,),
                ).fetchall():
                    nid = nxt["blocked_id"]
                    if nid == blocker_id:
                        raise ConflictError("Dependency would create a cycle")
                    if nid not in visited:
                        visited.add(nid)
                        queue.append(nid)
            conn.execute(
                "INSERT OR IGNORE INTO issue_dependencies (blocker_id, blocked_id, created_at) VALUES (?, ?, ?)",
                (blocker_id, blocked_id, now),
            )
        return {"blocker_id": blocker_id, "blocked_id": blocked_id}

    def remove_dependency(self, blocker_id: str, blocked_id: str) -> dict[str, Any]:
        with self.transaction() as conn:
            for iid in (blocker_id, blocked_id):
                if (
                    conn.execute(
                        """
                        SELECT 1
                        FROM issues i
                        JOIN projects p ON p.id = i.project_id
                        WHERE i.id = ? AND i.deleted_at IS NULL AND p.deleted_at IS NULL
                        """,
                        (iid,),
                    ).fetchone()
                    is None
                ):
                    raise NotFoundError(f"Issue not found: {iid}")
            cur = conn.execute(
                "DELETE FROM issue_dependencies WHERE blocker_id = ? AND blocked_id = ?",
                (blocker_id, blocked_id),
            )
            if cur.rowcount == 0:
                raise NotFoundError("Dependency not found")
        return {"removed": True, "blocker_id": blocker_id, "blocked_id": blocked_id}

    # ------------------------------------------------------------------
    # Labels (workspace-wide)
    # ------------------------------------------------------------------

    def list_labels(self) -> list[dict[str, Any]]:
        with self.read() as conn:
            return [
                dict(r)
                for r in conn.execute("SELECT * FROM labels ORDER BY name ASC").fetchall()
            ]

    def create_label(self, *, name: str, color: str = "#8b5cf6") -> dict[str, Any]:
        clean = name.strip()
        if not clean:
            raise ConflictError("Label name cannot be empty")
        now = _utc_now()
        label_id = _new_id()
        try:
            with self.transaction() as conn:
                conn.execute(
                    "INSERT INTO labels (id, name, color, created_at) VALUES (?, ?, ?, ?)",
                    (label_id, clean, color, now),
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Label '{clean}' already exists") from exc
        with self.read() as conn:
            return dict(conn.execute("SELECT * FROM labels WHERE id = ?", (label_id,)).fetchone())

    def delete_label(self, label_id: str) -> dict[str, Any]:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM labels WHERE id = ?", (label_id,))
            if cur.rowcount == 0:
                raise NotFoundError(f"Label not found: {label_id}")
        return {"deleted": True, "id": label_id}

    # ------------------------------------------------------------------
    # Comments (on Issues and Specs)
    # ------------------------------------------------------------------

    def list_comments(self, *, entity_type: str, entity_id: str) -> list[dict[str, Any]]:
        if entity_type not in ("issue", "spec"):
            raise ConflictError(f"Invalid entity_type: {entity_type}")
        table = "issues" if entity_type == "issue" else "specs"
        with self.read() as conn:
            if (
                conn.execute(
                    f"""
                    SELECT 1
                    FROM {table} e
                    JOIN projects p ON p.id = e.project_id
                    WHERE e.id = ? AND e.deleted_at IS NULL AND p.deleted_at IS NULL
                    """,
                    (entity_id,),
                ).fetchone()
                is None
            ):
                raise NotFoundError(f"{entity_type.capitalize()} not found: {entity_id}")
            rows = conn.execute(
                """
                SELECT * FROM comments
                WHERE entity_type = ? AND entity_id = ?
                ORDER BY created_at ASC
                """,
                (entity_type, entity_id),
            ).fetchall()
            return [dict(r) for r in rows]

    def add_comment(
        self,
        *,
        entity_type: str,
        entity_id: str,
        body: str,
        author: str = "user",
    ) -> dict[str, Any]:
        if entity_type not in ("issue", "spec"):
            raise ConflictError(f"Invalid entity_type: {entity_type}")
        clean_author = _require_non_empty(author, "Comment author")
        clean_body = _require_non_empty(body, "Comment body")
        table = "issues" if entity_type == "issue" else "specs"
        now = _utc_now()
        comment_id = _new_id()
        with self.transaction() as conn:
            if (
                conn.execute(
                    f"""
                    SELECT 1
                    FROM {table} e
                    JOIN projects p ON p.id = e.project_id
                    WHERE e.id = ? AND e.deleted_at IS NULL AND p.deleted_at IS NULL
                    """,
                    (entity_id,),
                ).fetchone()
                is None
            ):
                raise NotFoundError(f"{entity_type.capitalize()} not found: {entity_id}")
            conn.execute(
                """
                INSERT INTO comments (id, entity_type, entity_id, author, body, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (comment_id, entity_type, entity_id, clean_author, clean_body, now, now),
            )
            row = conn.execute("SELECT * FROM comments WHERE id = ?", (comment_id,)).fetchone()
            return dict(row)

    # ------------------------------------------------------------------
    # Cycles (per project, with progress stats)
    # ------------------------------------------------------------------

    def _enrich_cycle(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        cycle = dict(row)
        stats = conn.execute(
            """
            SELECT
                COUNT(*) AS total_issues,
                SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS completed_issues,
                SUM(CASE WHEN status IN ('in_progress', 'in_review') THEN 1 ELSE 0 END) AS active_issues
            FROM issues
            WHERE cycle_id = ? AND deleted_at IS NULL AND status != 'canceled'
            """,
            (cycle["id"],),
        ).fetchone()
        total = int(stats["total_issues"] or 0)
        done = int(stats["completed_issues"] or 0)
        cycle["total_issues"] = total
        cycle["completed_issues"] = done
        cycle["active_issues"] = int(stats["active_issues"] or 0)
        cycle["progress_percent"] = round((done / total) * 100, 1) if total > 0 else 0.0
        return cycle

    def list_cycles(self, *, project_id: str | None = None) -> list[dict[str, Any]]:
        clauses = ["p.deleted_at IS NULL"]
        params: list[Any] = []
        if project_id:
            clauses.append("c.project_id = ?")
            params.append(project_id)
        sql = f"""
            SELECT c.*, p.key AS project_key, p.name AS project_name
            FROM cycles c
            JOIN projects p ON p.id = c.project_id
            WHERE {' AND '.join(clauses)}
            ORDER BY c.start_date IS NULL, c.start_date ASC, c.created_at DESC
        """
        with self.read() as conn:
            return [self._enrich_cycle(conn, r) for r in conn.execute(sql, params).fetchall()]

    def create_cycle(
        self,
        *,
        project_id: str,
        name: str,
        description: str = "",
        start_date: str | None = None,
        end_date: str | None = None,
        status: str = "upcoming",
    ) -> dict[str, Any]:
        if status not in CYCLE_STATUSES:
            raise ConflictError(f"Invalid cycle status: {status}")
        norm_start = _normalize_iso_date(start_date, "start_date")
        norm_end = _normalize_iso_date(end_date, "end_date")
        if norm_start and norm_end and norm_end < norm_start:
            raise ConflictError("Cycle end_date cannot be earlier than start_date")
        clean_name = _require_non_empty(name, "Cycle name")
        now = _utc_now()
        cycle_id = _new_id()
        with self.transaction() as conn:
            if (
                conn.execute(
                    "SELECT 1 FROM projects WHERE id = ? AND deleted_at IS NULL", (project_id,)
                ).fetchone()
                is None
            ):
                raise NotFoundError(f"Project not found: {project_id}")
            conn.execute(
                """
                INSERT INTO cycles (id, project_id, name, description, start_date, end_date, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (cycle_id, project_id, clean_name, description, norm_start, norm_end, status, now, now),
            )
            row = conn.execute(
                """
                SELECT c.*, p.key AS project_key, p.name AS project_name
                FROM cycles c JOIN projects p ON p.id = c.project_id
                WHERE c.id = ?
                """,
                (cycle_id,),
            ).fetchone()
            return self._enrich_cycle(conn, row)

    def update_cycle(
        self,
        cycle_id: str,
        *,
        name: Any = _UNSET,
        description: Any = _UNSET,
        start_date: Any = _UNSET,
        end_date: Any = _UNSET,
        status: Any = _UNSET,
    ) -> dict[str, Any]:
        now = _utc_now()
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT c.*
                FROM cycles c
                JOIN projects p ON p.id = c.project_id
                WHERE c.id = ? AND p.deleted_at IS NULL
                """,
                (cycle_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Cycle not found: {cycle_id}")
            new_status = row["status"] if status is _UNSET or status is None else status
            if new_status not in CYCLE_STATUSES:
                raise ConflictError(f"Invalid cycle status: {new_status}")
            new_name = (
                row["name"]
                if name is _UNSET or name is None
                else _require_non_empty(name, "Cycle name")
            )
            new_start = (
                row["start_date"]
                if start_date is _UNSET
                else _normalize_iso_date(start_date, "start_date")
            )
            new_end = (
                row["end_date"] if end_date is _UNSET else _normalize_iso_date(end_date, "end_date")
            )
            if new_start and new_end and new_end < new_start:
                raise ConflictError("Cycle end_date cannot be earlier than start_date")
            conn.execute(
                """
                UPDATE cycles
                SET name = ?, description = ?, start_date = ?, end_date = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_name,
                    row["description"] if description is _UNSET or description is None else description,
                    new_start,
                    new_end,
                    new_status,
                    now,
                    cycle_id,
                ),
            )
            out = conn.execute(
                """
                SELECT c.*, p.key AS project_key, p.name AS project_name
                FROM cycles c JOIN projects p ON p.id = c.project_id
                WHERE c.id = ?
                """,
                (cycle_id,),
            ).fetchone()
            return self._enrich_cycle(conn, out)

    def delete_cycle(self, cycle_id: str) -> dict[str, Any]:
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT c.id
                FROM cycles c
                JOIN projects p ON p.id = c.project_id
                WHERE c.id = ? AND p.deleted_at IS NULL
                """,
                (cycle_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Cycle not found: {cycle_id}")
            conn.execute("DELETE FROM cycles WHERE id = ?", (cycle_id,))
        return {"deleted": True, "id": cycle_id}

    # ------------------------------------------------------------------
    # Milestones (per project, with progress stats)
    # ------------------------------------------------------------------

    def _enrich_milestone(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        ms = dict(row)
        stats = conn.execute(
            """
            SELECT
                COUNT(*) AS total_issues,
                SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS completed_issues
            FROM issues
            WHERE milestone_id = ? AND deleted_at IS NULL AND status != 'canceled'
            """,
            (ms["id"],),
        ).fetchone()
        total = int(stats["total_issues"] or 0)
        done = int(stats["completed_issues"] or 0)
        ms["total_issues"] = total
        ms["completed_issues"] = done
        ms["progress_percent"] = round((done / total) * 100, 1) if total > 0 else 0.0
        return ms

    def list_milestones(self, *, project_id: str | None = None) -> list[dict[str, Any]]:
        clauses = ["p.deleted_at IS NULL"]
        params: list[Any] = []
        if project_id:
            clauses.append("m.project_id = ?")
            params.append(project_id)
        sql = f"""
            SELECT m.*, p.key AS project_key, p.name AS project_name
            FROM milestones m
            JOIN projects p ON p.id = m.project_id
            WHERE {' AND '.join(clauses)}
            ORDER BY m.target_date IS NULL, m.target_date ASC, m.created_at DESC
        """
        with self.read() as conn:
            return [self._enrich_milestone(conn, r) for r in conn.execute(sql, params).fetchall()]

    def create_milestone(
        self,
        *,
        project_id: str,
        name: str,
        description: str = "",
        target_date: str | None = None,
    ) -> dict[str, Any]:
        clean_name = _require_non_empty(name, "Milestone name")
        norm_target = _normalize_iso_date(target_date, "target_date")
        now = _utc_now()
        ms_id = _new_id()
        with self.transaction() as conn:
            if (
                conn.execute(
                    "SELECT 1 FROM projects WHERE id = ? AND deleted_at IS NULL", (project_id,)
                ).fetchone()
                is None
            ):
                raise NotFoundError(f"Project not found: {project_id}")
            conn.execute(
                """
                INSERT INTO milestones (id, project_id, name, description, target_date, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (ms_id, project_id, clean_name, description, norm_target, now, now),
            )
            row = conn.execute(
                """
                SELECT m.*, p.key AS project_key, p.name AS project_name
                FROM milestones m JOIN projects p ON p.id = m.project_id
                WHERE m.id = ?
                """,
                (ms_id,),
            ).fetchone()
            return self._enrich_milestone(conn, row)

    def update_milestone(
        self,
        milestone_id: str,
        *,
        name: Any = _UNSET,
        description: Any = _UNSET,
        target_date: Any = _UNSET,
    ) -> dict[str, Any]:
        now = _utc_now()
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT m.*
                FROM milestones m
                JOIN projects p ON p.id = m.project_id
                WHERE m.id = ? AND p.deleted_at IS NULL
                """,
                (milestone_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Milestone not found: {milestone_id}")
            new_name = (
                row["name"]
                if name is _UNSET or name is None
                else _require_non_empty(name, "Milestone name")
            )
            conn.execute(
                """
                UPDATE milestones
                SET name = ?, description = ?, target_date = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_name,
                    row["description"] if description is _UNSET or description is None else description,
                    (
                        row["target_date"]
                        if target_date is _UNSET
                        else _normalize_iso_date(target_date, "target_date")
                    ),
                    now,
                    milestone_id,
                ),
            )
            out = conn.execute(
                """
                SELECT m.*, p.key AS project_key, p.name AS project_name
                FROM milestones m JOIN projects p ON p.id = m.project_id
                WHERE m.id = ?
                """,
                (milestone_id,),
            ).fetchone()
            return self._enrich_milestone(conn, out)

    def delete_milestone(self, milestone_id: str) -> dict[str, Any]:
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT m.id
                FROM milestones m
                JOIN projects p ON p.id = m.project_id
                WHERE m.id = ? AND p.deleted_at IS NULL
                """,
                (milestone_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Milestone not found: {milestone_id}")
            conn.execute("DELETE FROM milestones WHERE id = ?", (milestone_id,))
        return {"deleted": True, "id": milestone_id}

    # ------------------------------------------------------------------
    # Archive (soft-deleted items)
    # ------------------------------------------------------------------

    def list_archive(self) -> dict[str, list[dict[str, Any]]]:
        with self.read() as conn:
            projects = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM projects WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC"
                ).fetchall()
            ]
            specs = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT s.*, p.key AS project_key, p.name AS project_name
                    FROM specs s JOIN projects p ON p.id = s.project_id
                    WHERE s.deleted_at IS NOT NULL
                    ORDER BY s.deleted_at DESC
                    """
                ).fetchall()
            ]
            issues = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT i.*, p.key AS project_key, p.name AS project_name
                    FROM issues i JOIN projects p ON p.id = i.project_id
                    WHERE i.deleted_at IS NOT NULL
                    ORDER BY i.deleted_at DESC
                    """
                ).fetchall()
            ]
        return {"projects": projects, "specs": specs, "issues": issues}
