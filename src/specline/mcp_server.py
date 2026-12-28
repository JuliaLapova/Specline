"""MCP server exposing full Specline workspace operations to AI agents."""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from specline.db import _UNSET, ConflictError, Database, NotFoundError

_F = TypeVar("_F", bound=Callable[..., Any])


def create_mcp_server(db: Database) -> MCPServer:
    """Create and wire an MCPServer instance backed by the given SQLite Database."""
    mcp = MCPServer(
        "specline",
        instructions=(
            "Specline is a local Spec-Driven Development workspace with projects, "
            "versioned specifications, issues, sub-issues, dependencies, labels, "
            "comments, cycles, milestones, and soft-delete archive. "
            "When an approved/in-progress spec is edited, its version increments and "
            "linked active issues get spec_outdated=true until acknowledge_spec_update is called."
        ),
    )

    def tool() -> Callable[[_F], _F]:
        """Register an MCP tool and surface domain errors cleanly via ToolError."""

        def decorator(fn: _F) -> _F:
            @wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                try:
                    return fn(*args, **kwargs)
                except (NotFoundError, ConflictError) as exc:
                    raise ToolError(str(exc)) from exc

            return mcp.tool()(wrapper)  # type: ignore[return-value]

        return decorator

    # --- Projects ---

    @tool()
    def list_projects(include_deleted: bool = False) -> list[dict[str, Any]]:
        """List all projects in Specline."""
        return db.list_projects(include_deleted=include_deleted)

    @tool()
    def get_project(project_id: str) -> dict[str, Any]:
        """Get a single active project by ID."""
        return db.get_project(project_id)

    @tool()
    def create_project(
        key: str,
        name: str,
        description: str = "",
        color: str = "#6366f1",
    ) -> dict[str, Any]:
        """Create a new project with a short alphanumeric key (e.g. 'SPEC')."""
        return db.create_project(key=key, name=name, description=description, color=color)

    @tool()
    def update_project(
        project_id: str,
        name: str | None = None,
        description: str | None = None,
        color: str | None = None,
    ) -> dict[str, Any]:
        """Update an existing project's metadata."""
        return db.update_project(project_id, name=name, description=description, color=color)

    @tool()
    def delete_project(project_id: str) -> dict[str, Any]:
        """Soft-delete (archive) a project."""
        return db.delete_project(project_id)

    @tool()
    def restore_project(project_id: str) -> dict[str, Any]:
        """Restore a soft-deleted project from the archive."""
        return db.restore_project(project_id)

    # --- Specifications (SDD) ---

    @tool()
    def list_specs(
        project_id: str | None = None,
        status: str | None = None,
        q: str | None = None,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        """List specifications with optional filters by project, status, or search text."""
        return db.list_specs(
            project_id=project_id, status=status, q=q, include_deleted=include_deleted
        )

    @tool()
    def get_spec(spec_id: str) -> dict[str, Any]:
        """Get a single specification including its current version and outdated issue count."""
        return db.get_spec(spec_id)

    @tool()
    def create_spec(
        project_id: str,
        title: str,
        content: str = "",
        status: str = "draft",
    ) -> dict[str, Any]:
        """Create a new Markdown specification in a project (status: draft|review|approved|in_progress|done)."""
        return db.create_spec(project_id=project_id, title=title, content=content, status=status)

    @tool()
    def update_spec(
        spec_id: str,
        title: str | None = None,
        content: str | None = None,
        status: str | None = None,
        summary: str | None = None,
    ) -> dict[str, Any]:
        """Update a specification. Editing content/title of an approved or in_progress spec increments version and marks active linked issues as spec_outdated."""
        return db.update_spec(
            spec_id, title=title, content=content, status=status, summary=summary
        )

    @tool()
    def delete_spec(spec_id: str) -> dict[str, Any]:
        """Soft-delete (archive) a specification."""
        return db.delete_spec(spec_id)

    @tool()
    def restore_spec(spec_id: str) -> dict[str, Any]:
        """Restore a soft-deleted specification from the archive."""
        return db.restore_spec(spec_id)

    @tool()
    def list_spec_versions(spec_id: str) -> list[dict[str, Any]]:
        """List all saved version snapshots of a specification (newest first)."""
        return db.list_spec_versions(spec_id)

    @tool()
    def export_spec_markdown(spec_id: str) -> str:
        """Export a specification as standalone Markdown with frontmatter."""
        return db.export_spec_markdown(spec_id)

    # --- Issues ---

    @tool()
    def list_issues(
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
    ) -> list[dict[str, Any]]:
        """List issues with rich filters, including outdated_only for SDD drift detection."""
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

    @tool()
    def get_issue(issue_id_or_key: str) -> dict[str, Any]:
        """Get full details of an issue by UUID or key (e.g. 'SPEC-1'), including sub-issues, dependencies, labels, and spec_outdated."""
        return db.get_issue(issue_id_or_key)

    @tool()
    def create_issue(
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
        """Create a new issue (or sub-issue) optionally linked to a spec, cycle, milestone, and labels."""
        return db.create_issue(
            project_id=project_id,
            title=title,
            description=description,
            status=status,
            priority=priority,
            parent_id=parent_id,
            spec_id=spec_id,
            spec_section=spec_section,
            cycle_id=cycle_id,
            milestone_id=milestone_id,
            label_ids=label_ids,
        )

    @tool()
    def update_issue(
        issue_id_or_key: str,
        title: str | None = None,
        description: str | None = None,
        status: str | None = None,
        priority: str | None = None,
        position: float | None = None,
        parent_id: str | None = None,
        clear_parent: bool = False,
        spec_id: str | None = None,
        spec_section: str | None = None,
        clear_spec: bool = False,
        clear_spec_section: bool = False,
        cycle_id: str | None = None,
        clear_cycle: bool = False,
        milestone_id: str | None = None,
        clear_milestone: bool = False,
        label_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Update an issue. Note: updating an issue does not clear spec_outdated; call acknowledge_spec_update explicitly."""
        if clear_parent and parent_id is not None:
            raise ConflictError("Cannot specify both clear_parent=True and parent_id")
        if clear_spec and spec_id is not None:
            raise ConflictError("Cannot specify both clear_spec=True and spec_id")
        if clear_spec and spec_section is not None:
            raise ConflictError("Cannot specify both clear_spec=True and spec_section")
        if clear_spec_section and spec_section is not None:
            raise ConflictError("Cannot specify both clear_spec_section=True and spec_section")
        if clear_cycle and cycle_id is not None:
            raise ConflictError("Cannot specify both clear_cycle=True and cycle_id")
        if clear_milestone and milestone_id is not None:
            raise ConflictError("Cannot specify both clear_milestone=True and milestone_id")
        return db.update_issue(
            issue_id_or_key,
            title=title if title is not None else _UNSET,
            description=description if description is not None else _UNSET,
            status=status if status is not None else _UNSET,
            priority=priority if priority is not None else _UNSET,
            position=position if position is not None else _UNSET,
            parent_id=None if clear_parent else (parent_id if parent_id is not None else _UNSET),
            spec_id=None if clear_spec else (spec_id if spec_id is not None else _UNSET),
            spec_section=(
                None
                if (clear_spec or clear_spec_section)
                else (spec_section if spec_section is not None else _UNSET)
            ),
            cycle_id=None if clear_cycle else (cycle_id if cycle_id is not None else _UNSET),
            milestone_id=(
                None
                if clear_milestone
                else (milestone_id if milestone_id is not None else _UNSET)
            ),
            label_ids=label_ids if label_ids is not None else _UNSET,
        )

    @tool()
    def acknowledge_spec_update(issue_id_or_key: str) -> dict[str, Any]:
        """Sync an issue to its linked spec's current version and clear the spec_outdated flag."""
        return db.acknowledge_spec_update(issue_id_or_key)

    @tool()
    def delete_issue(issue_id_or_key: str) -> dict[str, Any]:
        """Soft-delete (archive) an issue."""
        return db.delete_issue(issue_id_or_key)

    @tool()
    def restore_issue(issue_id_or_key: str) -> dict[str, Any]:
        """Restore a soft-deleted issue from the archive."""
        return db.restore_issue(issue_id_or_key)

    # --- Dependencies ---

    @tool()
    def add_dependency(blocker_id: str, blocked_id: str) -> dict[str, Any]:
        """Add a 'blocker_id blocks blocked_id' dependency (rejects cycles)."""
        return db.add_dependency(blocker_id, blocked_id)

    @tool()
    def remove_dependency(blocker_id: str, blocked_id: str) -> dict[str, Any]:
        """Remove a blocking dependency between two issues."""
        return db.remove_dependency(blocker_id, blocked_id)

    # --- Labels ---

    @tool()
    def list_labels() -> list[dict[str, Any]]:
        """List all workspace-wide labels."""
        return db.list_labels()

    @tool()
    def create_label(name: str, color: str = "#8b5cf6") -> dict[str, Any]:
        """Create a new workspace label."""
        return db.create_label(name=name, color=color)

    @tool()
    def delete_label(label_id: str) -> dict[str, Any]:
        """Delete a workspace label."""
        return db.delete_label(label_id)

    # --- Comments ---

    @tool()
    def list_comments(entity_type: str, entity_id: str) -> list[dict[str, Any]]:
        """List comments on an 'issue' or 'spec'."""
        return db.list_comments(entity_type=entity_type, entity_id=entity_id)

    @tool()
    def add_comment(
        entity_type: str,
        entity_id: str,
        body: str,
        author: str = "agent",
    ) -> dict[str, Any]:
        """Add a Markdown comment to an 'issue' or 'spec'."""
        return db.add_comment(
            entity_type=entity_type, entity_id=entity_id, body=body, author=author
        )

    # --- Cycles ---

    @tool()
    def list_cycles(project_id: str | None = None) -> list[dict[str, Any]]:
        """List cycles (sprints) with progress statistics."""
        return db.list_cycles(project_id=project_id)

    @tool()
    def create_cycle(
        project_id: str,
        name: str,
        description: str = "",
        start_date: str | None = None,
        end_date: str | None = None,
        status: str = "upcoming",
    ) -> dict[str, Any]:
        """Create a new cycle in a project (status: upcoming|active|completed)."""
        return db.create_cycle(
            project_id=project_id,
            name=name,
            description=description,
            start_date=start_date,
            end_date=end_date,
            status=status,
        )

    @tool()
    def update_cycle(
        cycle_id: str,
        name: str | None = None,
        description: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        clear_start_date: bool = False,
        clear_end_date: bool = False,
        status: str | None = None,
    ) -> dict[str, Any]:
        """Update an existing cycle."""
        if clear_start_date and start_date is not None:
            raise ConflictError("Cannot specify both clear_start_date=True and start_date")
        if clear_end_date and end_date is not None:
            raise ConflictError("Cannot specify both clear_end_date=True and end_date")
        return db.update_cycle(
            cycle_id,
            name=name if name is not None else _UNSET,
            description=description if description is not None else _UNSET,
            start_date=(
                None if clear_start_date else (start_date if start_date is not None else _UNSET)
            ),
            end_date=None if clear_end_date else (end_date if end_date is not None else _UNSET),
            status=status if status is not None else _UNSET,
        )

    @tool()
    def delete_cycle(cycle_id: str) -> dict[str, Any]:
        """Delete a cycle."""
        return db.delete_cycle(cycle_id)

    # --- Milestones ---

    @tool()
    def list_milestones(project_id: str | None = None) -> list[dict[str, Any]]:
        """List milestones with progress statistics."""
        return db.list_milestones(project_id=project_id)

    @tool()
    def create_milestone(
        project_id: str,
        name: str,
        description: str = "",
        target_date: str | None = None,
    ) -> dict[str, Any]:
        """Create a milestone in a project."""
        return db.create_milestone(
            project_id=project_id,
            name=name,
            description=description,
            target_date=target_date,
        )

    @tool()
    def update_milestone(
        milestone_id: str,
        name: str | None = None,
        description: str | None = None,
        target_date: str | None = None,
        clear_target_date: bool = False,
    ) -> dict[str, Any]:
        """Update an existing milestone."""
        if clear_target_date and target_date is not None:
            raise ConflictError("Cannot specify both clear_target_date=True and target_date")
        return db.update_milestone(
            milestone_id,
            name=name if name is not None else _UNSET,
            description=description if description is not None else _UNSET,
            target_date=(
                None if clear_target_date else (target_date if target_date is not None else _UNSET)
            ),
        )

    @tool()
    def delete_milestone(milestone_id: str) -> dict[str, Any]:
        """Delete a milestone."""
        return db.delete_milestone(milestone_id)

    # --- Archive ---

    @tool()
    def list_archive() -> dict[str, list[dict[str, Any]]]:
        """List soft-deleted projects, specs, and issues available for restoration."""
        return db.list_archive()

    return mcp
