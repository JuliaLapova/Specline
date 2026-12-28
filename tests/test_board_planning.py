"""Tests for Linear-like board & planning features: sub-issues, dependencies, labels, comments, cycles, milestones, search."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from specline.api import create_app


def _make_client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "specline.db", frontend_dist=tmp_path / "empty-dist")
    return TestClient(app)


def test_sub_issues_dependencies_and_cycle_guard(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        proj = client.post("/api/projects", json={"key": "LIN", "name": "Linear"}).json()
        i1 = client.post("/api/issues", json={"project_id": proj["id"], "title": "Root"}).json()
        i2 = client.post(
            "/api/issues",
            json={"project_id": proj["id"], "title": "Sub 1", "parent_id": i1["id"], "status": "done"},
        ).json()
        i3 = client.post(
            "/api/issues",
            json={"project_id": proj["id"], "title": "Sub 2", "parent_id": i1["id"], "status": "todo"},
        ).json()

        assert [i1["key"], i2["key"], i3["key"]] == ["LIN-1", "LIN-2", "LIN-3"]

        root = client.get(f"/api/issues/{i1['id']}").json()
        assert root["sub_issues_count"] == 2
        assert root["sub_issues_done_count"] == 1
        assert len(root["sub_issues"]) == 2

        # Parent cycle guard: i1 cannot become child of i2
        bad_parent = client.patch(f"/api/issues/{i1['id']}", json={"parent_id": i2["id"]})
        assert bad_parent.status_code == 400

        # Clearing parent_id with explicit null works
        detached = client.patch(f"/api/issues/{i3['id']}", json={"parent_id": None}).json()
        assert detached["parent_id"] is None

        # Blocking dependencies: i1 -> i2 -> i3, then i3 -> i1 must fail (cycle)
        assert client.post("/api/dependencies", json={"blocker_id": i1["id"], "blocked_id": i2["id"]}).status_code == 201
        assert client.post("/api/dependencies", json={"blocker_id": i2["id"], "blocked_id": i3["id"]}).status_code == 201
        cyc = client.post("/api/dependencies", json={"blocker_id": i3["id"], "blocked_id": i1["id"]})
        assert cyc.status_code == 400

        # Self-dependency must fail
        self_dep = client.post("/api/dependencies", json={"blocker_id": i1["id"], "blocked_id": i1["id"]})
        assert self_dep.status_code == 400

        i2_full = client.get(f"/api/issues/{i2['id']}").json()
        assert [b["key"] for b in i2_full["blocked_by"]] == ["LIN-1"]
        assert [b["key"] for b in i2_full["blocks"]] == ["LIN-3"]

        assert client.delete("/api/dependencies", params={"blocker_id": i1["id"], "blocked_id": i2["id"]}).status_code == 200
        assert client.get(f"/api/issues/{i2['id']}").json()["blocked_by"] == []

        # #2: Dependency cycle guard must NOT be bypassed via soft-delete + restore
        assert client.post("/api/dependencies", json={"blocker_id": i1["id"], "blocked_id": i2["id"]}).status_code == 201
        assert client.delete(f"/api/issues/{i2['id']}").status_code == 200
        bypass = client.post("/api/dependencies", json={"blocker_id": i3["id"], "blocked_id": i1["id"]})
        assert bypass.status_code == 400
        assert client.post(f"/api/issues/{i2['id']}/restore").status_code == 200


def test_labels_comments_cycles_milestones_and_filters(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        proj = client.post("/api/projects", json={"key": "PLN", "name": "Planning"}).json()
        spec = client.post(
            "/api/specs", json={"project_id": proj["id"], "title": "Roadmap Spec", "content": "Details"}
        ).json()

        lbl_bug = client.post("/api/labels", json={"name": "bug", "color": "#ef4444"}).json()
        lbl_mcp = client.post("/api/labels", json={"name": "mcp", "color": "#6366f1"}).json()

        cycle = client.post(
            "/api/cycles",
            json={
                "project_id": proj["id"],
                "name": "Cycle 1",
                "start_date": "2026-12-23",
                "end_date": "2027-01-06",
                "status": "active",
            },
        ).json()
        ms = client.post(
            "/api/milestones",
            json={"project_id": proj["id"], "name": "MVP Launch", "target_date": "2027-01-15"},
        ).json()

        a = client.post(
            "/api/issues",
            json={
                "project_id": proj["id"],
                "title": "Fix MCP timeout",
                "description": "Handle slow stdio startup",
                "status": "done",
                "priority": "urgent",
                "cycle_id": cycle["id"],
                "milestone_id": ms["id"],
                "label_ids": [lbl_bug["id"], lbl_mcp["id"]],
            },
        ).json()
        b = client.post(
            "/api/issues",
            json={
                "project_id": proj["id"],
                "title": "Add Kanban keyboard navigation",
                "status": "in_progress",
                "priority": "medium",
                "cycle_id": cycle["id"],
                "milestone_id": ms["id"],
                "label_ids": [lbl_mcp["id"]],
            },
        ).json()

        # Cycle and milestone progress = 1 / 2 = 50%
        cycles = client.get("/api/cycles", params={"project_id": proj["id"]}).json()
        assert cycles[0]["total_issues"] == 2
        assert cycles[0]["completed_issues"] == 1
        assert cycles[0]["progress_percent"] == 50.0

        milestones = client.get("/api/milestones", params={"project_id": proj["id"]}).json()
        assert milestones[0]["total_issues"] == 2
        assert milestones[0]["completed_issues"] == 1
        assert milestones[0]["progress_percent"] == 50.0

        # Comments on both issue and spec
        c1 = client.post(
            "/api/comments",
            json={"entity_type": "issue", "entity_id": a["id"], "author": "cursor-agent", "body": "Verified fix"},
        ).json()
        c2 = client.post(
            "/api/comments",
            json={"entity_type": "spec", "entity_id": spec["id"], "author": "user", "body": "Looks good"},
        ).json()
        assert c1["author"] == "cursor-agent"
        assert len(client.get("/api/comments", params={"entity_type": "issue", "entity_id": a["id"]}).json()) == 1
        assert len(client.get("/api/comments", params={"entity_type": "spec", "entity_id": spec["id"]}).json()) == 1
        assert c2["body"] == "Looks good"

        # Search and combined filters
        by_q = client.get("/api/issues", params={"q": "stdio"}).json()
        assert [i["id"] for i in by_q] == [a["id"]]

        by_label_and_status = client.get(
            "/api/issues", params={"label_id": lbl_mcp["id"], "status": "in_progress"}
        ).json()
        assert [i["id"] for i in by_label_and_status] == [b["id"]]

        # Clearing cycle_id with explicit null updates progress
        client.patch(f"/api/issues/{b['id']}", json={"cycle_id": None})
        cycles_after = client.get("/api/cycles", params={"project_id": proj["id"]}).json()
        assert cycles_after[0]["total_issues"] == 1
        assert cycles_after[0]["progress_percent"] == 100.0
