"""Tests for projects, SDD versioned specs, outdated-issue tracking, archive, and export."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from specline.api import create_app


def _make_client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "specline.db", frontend_dist=tmp_path / "empty-dist")
    return TestClient(app)


def test_sqlite_uses_wal_mode(tmp_path: Path) -> None:
    db_file = tmp_path / "specline.db"
    with _make_client(tmp_path) as client:
        res = client.get("/api/health")
        assert res.status_code == 200
    conn = sqlite3.connect(db_file)
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
    finally:
        conn.close()


def test_spec_versioning_and_outdated_issue_lifecycle(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        proj = client.post(
            "/api/projects",
            json={"key": "spec", "name": "Specline", "description": "Core"},
        ).json()
        assert proj["key"] == "SPEC"

        # Create draft spec -> v1
        spec = client.post(
            "/api/specs",
            json={
                "project_id": proj["id"],
                "title": "Auth & Sync",
                "content": "## Goal\nInitial draft",
                "status": "draft",
            },
        ).json()
        assert spec["current_version"] == 1
        assert spec["status"] == "draft"

        # Editing while draft keeps version 1
        spec = client.patch(
            f"/api/specs/{spec['id']}",
            json={"content": "## Goal\nRefined draft"},
        ).json()
        assert spec["current_version"] == 1

        # Approve spec -> still v1, status approved
        spec = client.patch(
            f"/api/specs/{spec['id']}",
            json={"status": "approved"},
        ).json()
        assert spec["status"] == "approved"
        assert spec["current_version"] == 1

        # Create issues across active and closed statuses
        active_issue = client.post(
            "/api/issues",
            json={
                "project_id": proj["id"],
                "title": "Implement sync",
                "status": "in_progress",
                "spec_id": spec["id"],
                "spec_section": "Requirements",
            },
        ).json()
        done_issue = client.post(
            "/api/issues",
            json={
                "project_id": proj["id"],
                "title": "Already finished",
                "status": "done",
                "spec_id": spec["id"],
            },
        ).json()
        canceled_issue = client.post(
            "/api/issues",
            json={
                "project_id": proj["id"],
                "title": "Dropped work",
                "status": "canceled",
                "spec_id": spec["id"],
            },
        ).json()

        assert active_issue["spec_outdated"] is False
        assert active_issue["spec_version_synced"] == 1

        # Edit approved spec content -> status stays approved, version becomes v2
        spec_v2 = client.patch(
            f"/api/specs/{spec['id']}",
            json={"content": "## Goal\nUpdated approved requirements", "summary": "Changed rule"},
        ).json()
        assert spec_v2["status"] == "approved"
        assert spec_v2["current_version"] == 2
        assert spec_v2["outdated_issues_count"] == 1

        versions = client.get(f"/api/specs/{spec['id']}/versions").json()
        assert [v["version"] for v in versions] == [2, 1]
        assert versions[0]["summary"] == "Changed rule"

        # Active issue is outdated; done and canceled are not
        refreshed_active = client.get(f"/api/issues/{active_issue['key']}").json()
        refreshed_done = client.get(f"/api/issues/{done_issue['id']}").json()
        refreshed_canceled = client.get(f"/api/issues/{canceled_issue['id']}").json()
        assert refreshed_active["spec_outdated"] is True
        assert refreshed_active["spec_current_version"] == 2
        assert refreshed_active["spec_version_synced"] == 1
        assert refreshed_done["spec_outdated"] is False
        assert refreshed_canceled["spec_outdated"] is False

        # Outdated filter returns only the active outdated issue
        outdated_list = client.get("/api/issues", params={"outdated_only": "true"}).json()
        assert [i["id"] for i in outdated_list] == [active_issue["id"]]

        # Normal issue update must NOT clear spec_outdated
        edited = client.patch(
            f"/api/issues/{active_issue['id']}",
            json={"priority": "high", "description": "Updated notes"},
        ).json()
        assert edited["spec_outdated"] is True

        # Explicit ack clears spec_outdated and updates spec_version_synced
        acked = client.post(f"/api/issues/{active_issue['id']}/ack-spec").json()
        assert acked["spec_outdated"] is False
        assert acked["spec_version_synced"] == 2

        # Export Markdown & Content-Disposition header safety
        export_res = client.get(f"/api/specs/{spec['id']}/export")
        assert export_res.status_code == 200
        assert "version: v2" in export_res.text
        assert "Updated approved requirements" in export_res.text
        cd = export_res.headers.get("content-disposition", "")
        assert cd.startswith('attachment; filename="')
        assert "\r" not in cd and "\n" not in cd

        special_spec = client.post(
            "/api/specs",
            json={"project_id": proj["id"], "title": 'Спека: "v1"\nnext', "content": "body"},
        ).json()
        special_export = client.get(f"/api/specs/{special_spec['id']}/export")
        assert special_export.status_code == 200
        assert 'title: "Спека: \\"v1\\"\\nnext"' in special_export.text
        special_cd = special_export.headers.get("content-disposition", "")
        assert special_cd == 'attachment; filename="spec-spec-v1.md"'

        # Explicit null on non-nullable PATCH fields & invalid enum filters return 422
        assert client.patch(f"/api/projects/{proj['id']}", json={"name": None}).status_code == 422
        assert client.patch(f"/api/specs/{spec['id']}", json={"title": None}).status_code == 422
        assert client.patch(f"/api/issues/{active_issue['id']}", json={"status": None}).status_code == 422
        assert client.get("/api/specs", params={"status": "bogus"}).status_code == 422
        assert client.get("/api/issues", params={"status": "bogus"}).status_code == 422
        assert client.get("/api/issues", params={"priority": "bogus"}).status_code == 422

        # Cycle with end_date < start_date is rejected
        assert (
            client.post(
                "/api/cycles",
                json={
                    "project_id": proj["id"],
                    "name": "Bad dates",
                    "start_date": "2026-12-20",
                    "end_date": "2026-12-10",
                },
            ).status_code
            == 422
        )

        # Whitespace-only comment author is rejected
        assert (
            client.post(
                "/api/comments",
                json={
                    "entity_type": "issue",
                    "entity_id": active_issue["id"],
                    "author": "   ",
                    "body": "Hello",
                },
            ).status_code
            == 422
        )


def test_soft_delete_archive_and_restore(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        proj = client.post("/api/projects", json={"key": "ARC", "name": "Archive Test"}).json()
        spec = client.post(
            "/api/specs", json={"project_id": proj["id"], "title": "Spec A", "content": "text"}
        ).json()
        issue = client.post(
            "/api/issues", json={"project_id": proj["id"], "title": "Task A", "spec_id": spec["id"]}
        ).json()

        assert client.delete(f"/api/issues/{issue['id']}").status_code == 200
        assert client.delete(f"/api/specs/{spec['id']}").status_code == 200
        assert client.delete(f"/api/projects/{proj['id']}").status_code == 200

        assert client.get("/api/projects").json() == []
        archive = client.get("/api/archive").json()
        assert len(archive["projects"]) == 1
        assert len(archive["specs"]) == 1
        assert len(archive["issues"]) == 1

        assert client.post(f"/api/projects/{proj['id']}/restore").status_code == 200
        assert client.post(f"/api/specs/{spec['id']}/restore").status_code == 200
        assert client.post(f"/api/issues/{issue['id']}/restore").status_code == 200

        assert len(client.get("/api/projects").json()) == 1
        assert len(client.get("/api/specs").json()) == 1
        assert len(client.get("/api/issues").json()) == 1


def test_review_regressions_db_integrity_and_search(tmp_path: Path) -> None:
    """Regressions for findings #1, #3, #4, #5, #6, #7."""
    from platformdirs.windows import Windows

    from specline import config as cfg

    # #5: Windows default DB path must pass appauthor=False (no doubled appname)
    win_dir = Windows(appname=cfg.APP_NAME, appauthor=False)._append_parts(r"C:\Users\u\AppData\Local")
    assert win_dir.replace("\\", "/").endswith("/specline")
    assert not win_dir.replace("\\", "/").endswith("/specline/specline")
    # Verify resolve_db_path itself calls user_data_dir with appauthor=False
    import inspect

    assert "appauthor=False" in inspect.getsource(cfg.resolve_db_path)

    with _make_client(tmp_path) as client:
        proj = client.post("/api/projects", json={"key": "REG", "name": "Regression"}).json()
        spec = client.post(
            "/api/specs",
            json={"project_id": proj["id"], "title": "Авторизация", "content": "v1 approved", "status": "approved"},
        ).json()
        parent = client.post(
            "/api/issues",
            json={"project_id": proj["id"], "title": "Авторизация OAuth", "spec_id": spec["id"], "status": "todo"},
        ).json()
        child = client.post(
            "/api/issues",
            json={"project_id": proj["id"], "title": "Sub_task 50%", "parent_id": parent["id"], "spec_id": spec["id"]},
        ).json()

        # #3: Approved spec version history must be immutable even if status changes to review/done and text is edited
        assert client.patch(f"/api/specs/{spec['id']}", json={"status": "review"}).status_code == 200
        edited_spec = client.patch(
            f"/api/specs/{spec['id']}", json={"content": "v2 rewritten in review"}
        ).json()
        assert edited_spec["current_version"] == 2
        assert client.patch(f"/api/specs/{spec['id']}", json={"status": "approved"}).status_code == 200
        versions = client.get(f"/api/specs/{spec['id']}/versions").json()
        assert [v["version"] for v in versions] == [2, 1]
        assert versions[1]["content"] == "v1 approved"
        assert versions[1]["status"] == "approved"
        assert client.get(f"/api/issues/{parent['id']}").json()["spec_outdated"] is True

        # #7: Case-insensitive Cyrillic search and escaped LIKE metacharacters (% and _)
        assert [s["id"] for s in client.get("/api/specs", params={"q": "авторизация"}).json()] == [spec["id"]]
        assert [i["id"] for i in client.get("/api/issues", params={"q": "авторизация"}).json()] == [parent["id"]]
        assert [i["id"] for i in client.get("/api/issues", params={"q": "_"}).json()] == [child["id"]]
        assert [i["id"] for i in client.get("/api/issues", params={"q": "50%"}).json()] == [child["id"]]

        # #1: Soft-deleting linked spec or parent issue must NOT block editing linked issues
        assert client.delete(f"/api/specs/{spec['id']}").status_code == 200
        assert client.patch(f"/api/issues/{parent['id']}", json={"status": "in_progress"}).status_code == 200
        assert client.delete(f"/api/issues/{parent['id']}").status_code == 200
        assert client.patch(f"/api/issues/{child['id']}", json={"status": "done"}).status_code == 200

        # Restore spec & parent for next checks
        assert client.post(f"/api/specs/{spec['id']}/restore").status_code == 200
        assert client.post(f"/api/issues/{parent['id']}/restore").status_code == 200

        # #4: Soft-deleting project must block direct access/mutation and prevent child restore into limbo
        assert client.post("/api/dependencies", json={"blocker_id": parent["id"], "blocked_id": child["id"]}).status_code == 201
        assert (
            client.post(
                "/api/comments",
                json={"entity_type": "issue", "entity_id": parent["id"], "body": "Before archive"},
            ).status_code
            == 201
        )
        assert client.delete(f"/api/issues/{child['id']}").status_code == 200
        assert client.delete(f"/api/projects/{proj['id']}").status_code == 200
        assert client.get(f"/api/specs/{spec['id']}").status_code == 404
        assert client.get(f"/api/specs/{spec['id']}/versions").status_code == 404
        assert client.patch(f"/api/issues/{parent['id']}", json={"title": "Nope"}).status_code == 404
        assert (
            client.get(
                "/api/comments",
                params={"entity_type": "issue", "entity_id": parent["id"]},
            ).status_code
            == 404
        )
        assert (
            client.delete(
                "/api/dependencies",
                params={"blocker_id": parent["id"], "blocked_id": child["id"]},
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/comments",
                json={"entity_type": "issue", "entity_id": parent["id"], "body": "Nope"},
            ).status_code
            == 404
        )
        assert client.post(f"/api/issues/{child['id']}/restore").status_code == 400

        # Restore project, then child restore works
        assert client.post(f"/api/projects/{proj['id']}/restore").status_code == 200
        assert client.post(f"/api/issues/{child['id']}/restore").status_code == 200

        # #6: Reject whitespace-only titles/names, non-ASCII keys, non-finite positions (both REST 422 and direct DB ConflictError)
        assert client.post("/api/projects", json={"key": "WSP", "name": "   "}).status_code == 422
        assert client.post("/api/specs", json={"project_id": proj["id"], "title": "   "}).status_code == 422
        assert client.post("/api/issues", json={"project_id": proj["id"], "title": "   "}).status_code == 422
        nan_res = client.patch(
            f"/api/issues/{parent['id']}",
            content='{"position": NaN}',
            headers={"Content-Type": "application/json"},
        )
        assert nan_res.status_code == 422
        inf_res = client.patch(
            f"/api/issues/{parent['id']}",
            content='{"position": Infinity}',
            headers={"Content-Type": "application/json"},
        )
        assert inf_res.status_code == 422

        # #23: Non-JSON content-type body produces 422 (never 500 TypeError on bytes)
        form_res = client.post(
            "/api/projects",
            content=b'{"key":"AB","name":"Test"}',
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        assert form_res.status_code == 422

        # Direct DB guard checks (bypassing Pydantic)
        import pytest

        from specline.db import ConflictError

        db = client.app.state.db
        with pytest.raises(ConflictError):
            db.create_project(key="ß", name="Beta")
        with pytest.raises(ConflictError):
            db.update_issue(parent["id"], position=float("nan"))
        with pytest.raises(ConflictError):
            db.update_issue(parent["id"], position=float("inf"))


def test_review_round2_invariants_validation_and_export(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "r2.db")
    with TestClient(app) as client:
        proj = client.post("/api/projects", json={"key": "R2", "name": "Round 2"}).json()

        # 1. Draft spec with linked active issue: editing text (e.g. while approving) must increment version & flag spec_outdated
        draft_spec = client.post(
            "/api/specs",
            json={"project_id": proj["id"], "title": "Draft S", "content": "v1 draft", "status": "draft"},
        ).json()
        linked = client.post(
            "/api/issues",
            json={"project_id": proj["id"], "title": "Task on draft", "spec_id": draft_spec["id"]},
        ).json()
        assert linked["spec_version_synced"] == 1
        assert linked["spec_outdated"] is False

        promoted = client.patch(
            f"/api/specs/{draft_spec['id']}",
            json={"content": "v2 approved text", "status": "approved"},
        ).json()
        assert promoted["current_version"] == 2
        linked_after = client.get(f"/api/issues/{linked['id']}").json()
        assert linked_after["spec_outdated"] is True

        # 1b. Soft-deleted spec reports outdated_issues_count == 0 (consistent with issue.spec_outdated == False)
        deleted_spec = client.delete(f"/api/specs/{draft_spec['id']}").json()
        assert deleted_spec["outdated_issues_count"] == 0

        # 2. Database.read() provides a consistent WAL snapshot across multiple SELECTs
        db = client.app.state.db
        with db.read() as rconn:
            c1 = rconn.execute("SELECT COUNT(*) FROM issues").fetchone()[0]
            db.create_issue(project_id=proj["id"], title="Concurrent write")
            c2 = rconn.execute("SELECT COUNT(*) FROM issues").fetchone()[0]
            assert c1 == c2

        # 3a. Exported Markdown YAML frontmatter safely escapes newlines/colons in title
        tricky_spec = client.post(
            "/api/specs",
            json={
                "project_id": proj["id"],
                "title": "My Spec: v1\n---\n# Injected",
                "content": "Body",
                "status": "approved",
            },
        ).json()
        exported = client.get(f"/api/specs/{tricky_spec['id']}/export").text
        frontmatter = exported.split("---\n")[1]
        assert "# Injected" not in frontmatter.splitlines()

        # 3b. Cycle end_date < start_date is rejected (both REST 422/400 and DB ConflictError)
        bad_cycle = client.post(
            "/api/cycles",
            json={
                "project_id": proj["id"],
                "name": "Backwards",
                "start_date": "2026-12-31",
                "end_date": "2026-01-01",
            },
        )
        assert bad_cycle.status_code in (400, 422)

        # 4a. Explicit null on non-nullable PATCH fields returns 422 instead of silent 200
        assert client.patch(f"/api/issues/{linked['id']}", json={"title": None}).status_code == 422
        assert client.patch(f"/api/issues/{linked['id']}", json={"status": None}).status_code == 422
        assert client.patch(f"/api/specs/{tricky_spec['id']}", json={"title": None}).status_code == 422
        assert client.patch(f"/api/projects/{proj['id']}", json={"name": None}).status_code == 422

        # 4b. Invalid enum query filters return 422 instead of silent 200 []
        assert client.get("/api/issues", params={"status": "not_a_status"}).status_code == 422
        assert client.get("/api/issues", params={"priority": "ultra"}).status_code == 422
        assert client.get("/api/specs", params={"status": "bogus"}).status_code == 422

        # 5. ISO date validation for cycles (rejects non-YYYY-MM-DD, normalizes "" to None)
        assert (
            client.post(
                "/api/cycles",
                json={"project_id": proj["id"], "name": "Bad fmt", "start_date": "not-a-date"},
            ).status_code
            == 422
        )
        empty_date_cycle = client.post(
            "/api/cycles",
            json={"project_id": proj["id"], "name": "Empty date", "start_date": "", "end_date": "2026-12-31"},
        )
        assert empty_date_cycle.status_code == 201
        assert empty_date_cycle.json()["start_date"] is None

        # 6. /api/health checks real DB schema and sqlite3.OperationalError maps to 503
        import sqlite3

        assert client.get("/api/health").status_code == 200
        orig_ping = db.ping

        def failing_ping() -> None:
            raise sqlite3.OperationalError("database is locked")

        db.ping = failing_ping  # type: ignore[method-assign]
        try:
            health_503 = client.get("/api/health")
            assert health_503.status_code == 503
            assert "database is locked" in health_503.json()["detail"]
        finally:
            db.ping = orig_ping  # type: ignore[method-assign]


