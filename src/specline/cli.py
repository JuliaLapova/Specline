"""CLI entry point: `uv run specline` (web + HTTP MCP) and `uv run specline mcp` (stdio)."""

from __future__ import annotations

import argparse
import sys

import uvicorn

from specline.api import create_app
from specline.config import DEFAULT_HOST, DEFAULT_PORT, resolve_db_path
from specline.db import Database
from specline.mcp_server import create_mcp_server


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="specline",
        description="Specline — local Spec-Driven Development workspace with MCP.",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Bind host (default: {DEFAULT_HOST})")
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT, help=f"Bind port (default: {DEFAULT_PORT})"
    )
    parser.add_argument("--db", default=None, help="Override path to SQLite database file")
    parser.add_argument(
        "--frontend-dist",
        default=None,
        help="Override path to built frontend static directory",
    )

    subparsers = parser.add_subparsers(dest="command")
    mcp_parser = subparsers.add_parser(
        "mcp", help="Run Specline MCP server over stdio directly against SQLite"
    )
    mcp_parser.add_argument(
        "--db", default=argparse.SUPPRESS, help="Override path to SQLite database file"
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "mcp":
        db_path = resolve_db_path(args.db)
        db = Database(db_path)
        server = create_mcp_server(db)
        server.run(transport="stdio")
        return

    app = create_app(db_path=args.db, frontend_dist=args.frontend_dist, host=args.host)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main(sys.argv[1:])
