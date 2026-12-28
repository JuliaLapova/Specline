"""Tests for Specline MCP server over both Streamable HTTP (/mcp) and stdio (`specline mcp`)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from specline.api import create_app


def _mcp_http(client: TestClient, payload: dict[str, Any]) -> dict[str, Any]:
    res = client.post(
        "/mcp",
        json=payload,
        headers={
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
    )
    assert res.status_code == 200, f"Unexpected HTTP {res.status_code}: {res.text}"
    return res.json()


def _call_tool_http(client: TestClient, req_id: int, name: str, arguments: dict[str, Any]) -> Any:
    body = _mcp_http(
        client,
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
    )
    assert "result" in body, f"MCP error: {body}"
    result = body["result"]
    assert not result.get("isError"), f"Tool {name} returned error: {result}"
    if "structuredContent" in result and result["structuredContent"] is not None:
        sc = result["structuredContent"]
        return sc["result"] if isinstance(sc, dict) and list(sc.keys()) == ["result"] else sc
    text = result["content"][0]["text"]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def test_mcp_streamable_http_full_sdd_flow(tmp_path: Path) -> None:
    db_file = tmp_path / "specline.db"
    app = create_app(db_path=db_file, frontend_dist=tmp_path / "empty-dist")

    with TestClient(app, base_url="http://localhost:8420") as client:
        init = _mcp_http(
            client,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1.0"},
                },
            },
        )
        assert init["result"]["serverInfo"]["name"] == "specline"

        tools_resp = _mcp_http(
            client, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
        )
        tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
        assert {
            "create_project",
            "create_spec",
            "update_spec",
            "create_issue",
            "acknowledge_spec_update",
            "list_archive",
        }.issubset(tool_names)

        proj = _call_tool_http(client, 3, "create_project", {"key": "MCP", "name": "MCP Flow"})
        spec = _call_tool_http(
            client,
            4,
            "create_spec",
            {"project_id": proj["id"], "title": "API Spec", "content": "v1 body", "status": "approved"},
        )
        issue = _call_tool_http(
            client,
            5,
            "create_issue",
            {"project_id": proj["id"], "title": "Build endpoint", "spec_id": spec["id"]},
        )
        assert issue["spec_outdated"] is False

        # Agent updates approved spec -> v2, issue becomes outdated
        spec_v2 = _call_tool_http(
            client,
            6,
            "update_spec",
            {"spec_id": spec["id"], "content": "v2 body with stricter contract"},
        )
        assert spec_v2["current_version"] == 2
        assert spec_v2["status"] == "approved"

        issue_after = _call_tool_http(client, 7, "get_issue", {"issue_id_or_key": issue["key"]})
        assert issue_after["spec_outdated"] is True

        # Agent acknowledges spec update
        issue_acked = _call_tool_http(
            client, 8, "acknowledge_spec_update", {"issue_id_or_key": issue["key"]}
        )
        assert issue_acked["spec_outdated"] is False

        # Soft-delete and restore through MCP
        _call_tool_http(client, 9, "delete_issue", {"issue_id_or_key": issue["key"]})
        archive = _call_tool_http(client, 10, "list_archive", {})
        assert len(archive["issues"]) == 1
        restored = _call_tool_http(client, 11, "restore_issue", {"issue_id_or_key": issue["key"]})
        assert restored["deleted_at"] is None

        # Full CRUD coverage for projects, specs (draft -> approved -> versions -> export -> delete/restore),
        # comments, cycles, milestones, clear_* fields, and domain error messages (#6, #9, #10)
        assert len(_call_tool_http(client, 12, "list_projects", {})) == 1
        updated_proj = _call_tool_http(client, 13, "update_project", {"project_id": proj["id"], "name": "MCP Flow Updated"})
        assert updated_proj["name"] == "MCP Flow Updated"

        draft_spec = _call_tool_http(
            client, 14, "create_spec", {"project_id": proj["id"], "title": "Draft Spec", "content": "d1", "status": "draft"}
        )
        approved_spec = _call_tool_http(client, 15, "update_spec", {"spec_id": draft_spec["id"], "status": "approved"})
        assert approved_spec["status"] == "approved"
        versions = _call_tool_http(client, 16, "list_spec_versions", {"spec_id": spec["id"]})
        assert [v["version"] for v in versions] == [2, 1]
        md_export = _call_tool_http(client, 17, "export_spec_markdown", {"spec_id": spec["id"]})
        assert "v2 body with stricter contract" in md_export

        # Comments, cycles, milestones + clearing nullable fields (#10)
        _call_tool_http(
            client, 18, "add_comment", {"entity_type": "issue", "entity_id": issue["id"], "body": "Agent note", "author": "agent"}
        )
        comments = _call_tool_http(client, 19, "list_comments", {"entity_type": "issue", "entity_id": issue["id"]})
        assert len(comments) == 1 and comments[0]["body"] == "Agent note"

        cyc = _call_tool_http(
            client,
            20,
            "create_cycle",
            {"project_id": proj["id"], "name": "Sprint 1", "start_date": "2026-01-01", "end_date": "2026-01-14"},
        )
        cyc_cleared = _call_tool_http(
            client, 21, "update_cycle", {"cycle_id": cyc["id"], "clear_start_date": True, "clear_end_date": True}
        )
        assert cyc_cleared["start_date"] is None and cyc_cleared["end_date"] is None

        ms = _call_tool_http(
            client, 22, "create_milestone", {"project_id": proj["id"], "name": "M1", "target_date": "2026-02-01"}
        )
        ms_cleared = _call_tool_http(
            client, 23, "update_milestone", {"milestone_id": ms["id"], "clear_target_date": True}
        )
        assert ms_cleared["target_date"] is None

        iss_sec = _call_tool_http(
            client, 24, "update_issue", {"issue_id_or_key": issue["key"], "spec_section": "Goal"}
        )
        assert iss_sec["spec_section"] == "Goal"
        iss_sec_cleared = _call_tool_http(
            client, 25, "update_issue", {"issue_id_or_key": issue["key"], "clear_spec_section": True}
        )
        assert iss_sec_cleared["spec_section"] is None and iss_sec_cleared["spec_id"] == spec["id"]

        # #9: MCP domain errors must preserve the real reason instead of generic "Error executing tool ..."
        err_resp = _mcp_http(
            client,
            {
                "jsonrpc": "2.0",
                "id": 26,
                "method": "tools/call",
                "params": {"name": "get_issue", "arguments": {"issue_id_or_key": "NOPE-999"}},
            },
        )["result"]
        assert err_resp["isError"] is True
        assert "NOPE-999" in err_resp["content"][0]["text"]

        # #6: MCP must reject non-ASCII / 1-char project keys and empty titles
        bad_key = _mcp_http(
            client,
            {
                "jsonrpc": "2.0",
                "id": 27,
                "method": "tools/call",
                "params": {"name": "create_project", "arguments": {"key": "ПРОЕКТ", "name": "Test"}},
            },
        )["result"]
        assert bad_key["isError"] is True
        bad_title = _mcp_http(
            client,
            {
                "jsonrpc": "2.0",
                "id": 28,
                "method": "tools/call",
                "params": {"name": "create_issue", "arguments": {"project_id": proj["id"], "title": "   "}},
            },
        )["result"]
        assert bad_title["isError"] is True


def test_cli_db_flag_order_and_custom_host_mcp(tmp_path: Path) -> None:
    """Regressions for #8 (`specline --db X mcp`) and #11 (non-default --host on /mcp)."""
    from specline.cli import build_parser

    parsed_before = build_parser().parse_args(["--db", "/custom/a.db", "mcp"])
    assert parsed_before.db == "/custom/a.db"
    parsed_after = build_parser().parse_args(["mcp", "--db", "/custom/b.db"])
    assert parsed_after.db == "/custom/b.db"

    app = create_app(db_path=tmp_path / "host.db", frontend_dist=tmp_path / "empty-dist", host="0.0.0.0")
    with TestClient(app, base_url="http://192.168.1.10:8420") as client:
        res = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            headers={"Accept": "application/json, text/event-stream"},
        )
        assert res.status_code == 200


def test_mcp_stdio_shares_wal_database_with_http(tmp_path: Path) -> None:
    db_file = tmp_path / "shared.db"
    run_cwd = tmp_path / "cwd"
    run_cwd.mkdir()
    app = create_app(db_path=db_file, frontend_dist=tmp_path / "empty-dist")

    # Seed project via HTTP REST API first
    with TestClient(app, base_url="http://localhost:8420") as client:
        proj = client.post("/api/projects", json={"key": "STD", "name": "Stdio Project"}).json()

        # Run `specline mcp --db <shared.db>` from a different portable cwd (#14)
        proc = subprocess.Popen(
            [sys.executable, "-m", "specline.cli", "mcp", "--db", str(db_file)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(run_cwd),
        )
        try:
            assert proc.stdin is not None and proc.stdout is not None
            messages = [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "stdio-test", "version": "1.0"},
                    },
                },
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "create_issue",
                        "arguments": {
                            "project_id": proj["id"],
                            "title": "Created over stdio MCP",
                        },
                    },
                },
            ]
            for msg in messages:
                proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()

            init_line = proc.stdout.readline()
            assert json.loads(init_line)["id"] == 1
            call_line = proc.stdout.readline()
            call_resp = json.loads(call_line)
            assert call_resp["id"] == 2
            assert not call_resp["result"].get("isError")
        finally:
            proc.terminate()
            proc.wait(timeout=5)

        # Verify the issue created via stdio is immediately visible over HTTP REST API
        issues = client.get("/api/issues", params={"project_id": proj["id"]}).json()
        assert len(issues) == 1
        assert issues[0]["title"] == "Created over stdio MCP"


def test_cli_serve_forwards_host_to_create_app(tmp_path: Path, monkeypatch: Any) -> None:
    import uvicorn

    from specline import cli

    captured: dict[str, Any] = {}

    def fake_create_app(
        *, db_path: Any = None, frontend_dist: Any = None, host: str = "127.0.0.1"
    ) -> Any:
        captured["db_path"] = db_path
        captured["frontend_dist"] = frontend_dist
        captured["host"] = host
        return object()

    def fake_uvicorn_run(app: Any, *, host: str, port: int) -> None:
        captured["uvicorn_host"] = host
        captured["uvicorn_port"] = port

    monkeypatch.setattr(cli, "create_app", fake_create_app)
    monkeypatch.setattr(uvicorn, "run", fake_uvicorn_run)

    cli.main(["--host", "0.0.0.0", "--port", "9001", "--db", str(tmp_path / "cli.db")])
    assert captured["host"] == "0.0.0.0"
    assert captured["uvicorn_host"] == "0.0.0.0"
    assert captured["uvicorn_port"] == 9001


def test_mcp_host_without_port_and_tool_contracts(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "mcp_contracts.db", frontend_dist=tmp_path / "empty-dist")
    # Host: localhost without :port must work (e.g. port 80 / local reverse proxy)
    with TestClient(app, base_url="http://localhost") as client:
        tools = _mcp_http(
            client, {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        )["result"]["tools"]
        names = {t["name"] for t in tools}
        assert "get_project" in names

        proj = _call_tool_http(client, 2, "create_project", {"key": "MCP", "name": "MCP Proj"})
        fetched = _call_tool_http(client, 3, "get_project", {"project_id": proj["id"]})
        assert fetched["id"] == proj["id"]

        spec = _call_tool_http(
            client,
            4,
            "create_spec",
            {"project_id": proj["id"], "title": "S", "content": "c", "status": "approved"},
        )
        issue = _call_tool_http(
            client,
            5,
            "create_issue",
            {"project_id": proj["id"], "title": "I", "spec_id": spec["id"]},
        )

        # Conflicting clear_spec=True + spec_id must return ToolError (isError=True)
        conflict_res = _mcp_http(
            client,
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "update_issue",
                    "arguments": {
                        "issue_id_or_key": issue["id"],
                        "clear_spec": True,
                        "spec_id": spec["id"],
                    },
                },
            },
        )
        assert conflict_res["result"].get("isError") is True

        # Conflicting clear_spec=True + spec_section must also return ToolError
        conflict_sec = _mcp_http(
            client,
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {
                    "name": "update_issue",
                    "arguments": {
                        "issue_id_or_key": issue["id"],
                        "clear_spec": True,
                        "spec_section": "Goal",
                    },
                },
            },
        )
        assert conflict_sec["result"].get("isError") is True

        # Invalid enum filters in MCP list_specs / list_issues must return ToolError (not silent [])
        for idx, (tool_name, args) in enumerate(
            [
                ("list_specs", {"status": "bogus"}),
                ("list_issues", {"status": "bogus"}),
                ("list_issues", {"priority": "bogus"}),
            ],
            start=8,
        ):
            bad_filter = _mcp_http(
                client,
                {
                    "jsonrpc": "2.0",
                    "id": idx,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": args},
                },
            )
            assert bad_filter["result"].get("isError") is True

        # Whitespace-only author in add_comment must return ToolError, not silently store "user"
        bad_author = _mcp_http(
            client,
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "add_comment",
                    "arguments": {
                        "entity_type": "issue",
                        "entity_id": issue["id"],
                        "body": "Hello",
                        "author": "   ",
                    },
                },
            },
        )
        assert bad_author["result"].get("isError") is True

