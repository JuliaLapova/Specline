import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { api } from "./api";
import { renderMarkdown } from "./utils/markdown";

const mockProject = {
  id: "proj-1",
  key: "SPEC",
  name: "Specline",
  description: "Main",
  color: "#5e6ad2",
  issue_counter: 2,
  created_at: "2026-12-23T00:00:00Z",
  updated_at: "2026-12-23T00:00:00Z",
  deleted_at: null,
};

const mockProjectB = {
  id: "proj-2",
  key: "BETA",
  name: "Beta Project",
  description: "Second",
  color: "#10b981",
  issue_counter: 1,
  created_at: "2026-12-23T00:00:00Z",
  updated_at: "2026-12-23T00:00:00Z",
  deleted_at: null,
};

const mockSpec = {
  id: "spec-1",
  project_id: "proj-1",
  project_key: "SPEC",
  project_name: "Specline",
  title: "SDD Core",
  status: "approved" as const,
  content: "## Цель\n- [ ] Версионирование\n- [x] Готово",
  current_version: 2,
  linked_issues_count: 1,
  outdated_issues_count: 1,
  created_at: "2026-12-23T00:00:00Z",
  updated_at: "2026-12-23T00:00:00Z",
  deleted_at: null,
};

const mockCycle = {
  id: "cyc-1",
  project_id: "proj-1",
  project_key: "SPEC",
  project_name: "Specline",
  name: "Cycle 1",
  description: "",
  start_date: "2026-12-23",
  end_date: "2027-01-06",
  status: "active" as const,
  total_issues: 1,
  completed_issues: 0,
  active_issues: 1,
  progress_percent: 0,
  created_at: "2026-12-23T00:00:00Z",
  updated_at: "2026-12-23T00:00:00Z",
};

const ACTIVE_STATUSES = new Set(["backlog", "todo", "in_progress", "in_review"]);

function makeIssue(overrides: Record<string, unknown> = {}) {
  const base = {
    id: "iss-1",
    project_id: "proj-1",
    project_key: "SPEC",
    project_name: "Specline",
    key: "SPEC-1",
    title: "Implement MCP",
    description: "Details **markdown**",
    status: "todo",
    priority: "high",
    position: 1000,
    parent_id: null,
    parent_key: null,
    spec_id: "spec-1",
    spec_title: "SDD Core",
    spec_status: "approved",
    spec_section: "Требования",
    spec_version_synced: 1,
    spec_current_version: 2,
    spec_outdated: true,
    cycle_id: "cyc-1",
    cycle_name: "Cycle 1",
    milestone_id: null,
    milestone_name: null,
    labels: [],
    blocks: [],
    blocked_by: [],
    sub_issues_count: 0,
    sub_issues_done_count: 0,
    sub_issues: [],
    comments_count: 0,
    created_at: "2026-12-23T00:00:00Z",
    updated_at: "2026-12-23T00:00:00Z",
    deleted_at: null,
    ...overrides,
  };
  base.spec_outdated = Boolean(
    base.spec_id &&
      ACTIVE_STATUSES.has(String(base.status)) &&
      base.spec_version_synced != null &&
      base.spec_current_version != null &&
      Number(base.spec_current_version) > Number(base.spec_version_synced)
  );
  return base;
}

describe("Markdown renderer (#15)", () => {
  it("renders checklists without escaping checkbox spans, preserves fenced code newlines, and protects inline code & URLs", () => {
    const html = renderMarkdown("- [ ] Требование 1\n- [x] Готово");
    expect(html).toContain('<span class="md-check">☐</span>');
    expect(html).toContain('<span class="md-check done">☑</span>');
    expect(html).not.toContain("&lt;span");

    const codeHtml = renderMarkdown("```\nconst a = 1;\nconst b = 2;\n```");
    expect(codeHtml).toBe("<pre><code>const a = 1;\nconst b = 2;</code></pre>");

    const inlineHtml = renderMarkdown("Файлы `*.ts` и `*.tsx` и [glob](https://example.com/*a*/*b*)");
    expect(inlineHtml).toContain("<code>*.ts</code>");
    expect(inlineHtml).toContain("<code>*.tsx</code>");
    expect(inlineHtml).toContain('href="https://example.com/*a*/*b*"');
    expect(inlineHtml).not.toContain("<em>");

    // Inline code nested inside link label must not leak placeholder tokens (#26)
    const nestedCodeLink = renderMarkdown("[`foo`](https://example.com/docs)");
    expect(nestedCodeLink).toContain(
      '<a href="https://example.com/docs" target="_blank" rel="noopener noreferrer"><code>foo</code></a>'
    );
    expect(nestedCodeLink).not.toContain("\u0000");

    // Literal NUL placeholder in input cannot hijack stashed tokens
    const nulInput = renderMarkdown("`secret` literal \u0000T0\u0000 text");
    expect(nulInput).toContain("<code>secret</code>");
    expect(nulInput).toContain("literal T0 text");

    // Inline code inside URL must not inject <code> tag inside href attribute
    const codeInUrl = renderMarkdown("[link](https://example.com/`foo`)");
    expect(codeInUrl).not.toContain('href="https://example.com/<code>');
  });
});

describe("API error formatting (#16)", () => {
  it("formats FastAPI 422 validation detail arrays into readable text instead of [object Object]", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            detail: [{ loc: ["body", "key"], msg: "String should have at least 2 characters" }],
          }),
          { status: 422, headers: { "Content-Type": "application/json" } }
        )
      )
    );
    await expect(api.createProject({ key: "A", name: "Test" })).rejects.toThrow(
      /String should have at least 2 characters/
    );
  });
});

describe("Specline UI core workflows", () => {
  let issueState = makeIssue();
  let betaIssue = makeIssue({
    id: "iss-2",
    project_id: "proj-2",
    project_key: "BETA",
    project_name: "Beta Project",
    key: "BETA-1",
    title: "Beta task",
    priority: "low",
    spec_id: null,
    spec_title: null,
    spec_status: null,
    spec_version_synced: null,
    spec_current_version: null,
    cycle_id: null,
    cycle_name: null,
  });
  let specState = { ...mockSpec };
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    window.localStorage.clear();
    issueState = makeIssue();
    betaIssue = makeIssue({
      id: "iss-2",
      project_id: "proj-2",
      project_key: "BETA",
      project_name: "Beta Project",
      key: "BETA-1",
      title: "Beta task",
      priority: "low",
      spec_id: null,
      spec_title: null,
      spec_status: null,
      spec_version_synced: null,
      spec_current_version: null,
      cycle_id: null,
      cycle_name: null,
    });
    specState = { ...mockSpec };

    fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      const json = (data: unknown, status = 200) =>
        new Response(JSON.stringify(data), {
          status,
          headers: { "Content-Type": "application/json" },
        });

      if (url.startsWith("/api/projects")) return json([mockProject, mockProjectB]);
      if (url.startsWith("/api/specs/spec-1/versions")) {
        return json([
          {
            id: "ver-2",
            spec_id: "spec-1",
            version: 2,
            title: specState.title,
            content: specState.content,
            status: "approved",
            summary: "Added checklist",
            created_at: "2026-12-23T00:01:00Z",
          },
        ]);
      }
      if (url.startsWith("/api/specs/spec-1") && method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}"));
        specState = {
          ...specState,
          ...body,
          current_version: specState.current_version + 1,
        };
        return json(specState);
      }
      if (url.startsWith("/api/specs")) {
        if (url.includes("project_id=proj-2")) return json([]);
        return json([specState]);
      }
      if (url.startsWith("/api/issues/iss-1/ack-spec") && method === "POST") {
        issueState = makeIssue({ ...issueState, spec_version_synced: 2 });
        return json(issueState);
      }
      if (url.startsWith("/api/issues/iss-1") && method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}"));
        issueState = makeIssue({ ...issueState, ...body });
        return json(issueState);
      }
      if (url.startsWith("/api/issues/iss-1")) return json(issueState);
      if (url.startsWith("/api/issues/iss-2")) return json(betaIssue);
      if (url.startsWith("/api/issues")) {
        if (url.includes("project_id=proj-1")) return json([issueState]);
        if (url.includes("project_id=proj-2")) return json([betaIssue]);
        return json([issueState, betaIssue]);
      }
      if (url.startsWith("/api/labels")) return json([]);
      if (url.startsWith("/api/cycles/cyc-1") && method === "DELETE") {
        return json({ detail: "Cycle locked" }, 400);
      }
      if (url.startsWith("/api/cycles")) {
        if (url.includes("project_id=proj-2")) return json([]);
        return json([mockCycle]);
      }
      if (url.startsWith("/api/milestones")) return json([]);
      if (url.startsWith("/api/comments")) return json([]);
      if (url.startsWith("/api/archive")) return json({ projects: [], specs: [], issues: [] });
      return json({});
    });
    vi.stubGlobal("fetch", fetchMock);
  });

  it("supports Kanban drag-and-drop, List view, filters, outdated ack preserving unsaved draft, theme, Ctrl+K, hotkeys, and Specs editor", async () => {
    render(<App />);

    // Card renders on Kanban with outdated badge and supports keyboard Enter to open
    const card = await screen.findByTestId("issue-card-SPEC-1");
    expect(card).toHaveTextContent("Implement MCP");
    expect(card).toHaveTextContent("Спека v2 (была v1)");
    fireEvent.keyDown(card, { key: "Enter" });
    expect(await screen.findByTestId("issue-outdated-banner")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });

    // Filter by priority hides Beta task and shows SPEC-1, and "Сбросить фильтры" resets it
    fireEvent.change(screen.getByLabelText("Фильтр по приоритету"), { target: { value: "high" } });
    expect(screen.queryByTestId("issue-card-BETA-1")).not.toBeInTheDocument();
    expect(screen.getByTestId("issue-card-SPEC-1")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Сбросить фильтры"));
    expect(screen.getByTestId("issue-card-BETA-1")).toBeInTheDocument();

    // Drag-and-drop from Todo to In Progress (remains active -> still outdated!)
    const inProgressCol = screen.getByTestId("kanban-col-in_progress");
    const dataTransfer = {
      data: {} as Record<string, string>,
      types: ["application/x-specline-issue"],
      setData(k: string, v: string) {
        this.data[k] = v;
      },
      getData(k: string) {
        return this.data[k] ?? "";
      },
    };
    fireEvent.dragStart(card, { dataTransfer });
    fireEvent.dragOver(inProgressCol, { dataTransfer });
    fireEvent.drop(inProgressCol, { dataTransfer });

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/issues/iss-1",
        expect.objectContaining({ method: "PATCH", body: JSON.stringify({ status: "in_progress" }) })
      );
    });

    // External arbitrary text dragOver/drop on Kanban must NOT highlight column or trigger PATCH
    const callsBeforeExtDrop = fetchMock.mock.calls.length;
    fireEvent.dragOver(inProgressCol, {
      dataTransfer: { types: ["text/plain"], getData: () => "random text" },
    });
    expect(inProgressCol.className).not.toContain("drag-over");
    fireEvent.drop(inProgressCol, {
      dataTransfer: { types: ["text/plain"], getData: (t: string) => (t === "text/plain" ? "random text" : "") },
    });
    expect(fetchMock.mock.calls.length).toBe(callsBeforeExtDrop);

    // Toggle to List view
    fireEvent.click(screen.getByText("Список"));
    expect(screen.getByTestId("issue-list-view")).toBeInTheDocument();

    // Open issue modal, edit draft title, click Ack -> draft title must NOT be wiped (#19)
    fireEvent.click(screen.getByText("Implement MCP"));
    const banner = await screen.findByTestId("issue-outdated-banner");
    expect(banner).toBeInTheDocument();
    const titleInput = screen.getByLabelText("Название задачи");
    fireEvent.change(titleInput, { target: { value: "Implement MCP (unsaved edit)" } });

    // Hotkey C must NOT open Create Issue modal while IssueDetailModal is open (#20)
    fireEvent.keyDown(window, { key: "c" });
    expect(screen.queryByTestId("create-issue-modal")).not.toBeInTheDocument();

    fireEvent.click(screen.getByText("Актуализировано"));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/issues/iss-1/ack-spec",
        expect.objectContaining({ method: "POST" })
      );
    });
    expect(screen.getByLabelText("Название задачи")).toHaveValue("Implement MCP (unsaved edit)");

    // Markdown preview toggle for issue description
    fireEvent.click(screen.getByText("Превью описания"));
    expect(screen.getByTestId("issue-desc-preview")).toContainHTML("<strong>markdown</strong>");

    // Opening Ctrl+K over IssueDetailModal and pressing Escape closes ONLY CommandPalette, preserving the modal draft
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(screen.getByTestId("command-palette")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("command-palette")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Название задачи")).toHaveValue("Implement MCP (unsaved edit)");

    // Picking an action from CommandPalette while IssueDetailModal is open closes the previous modal cleanly
    // Also verify ArrowDown + Enter navigation in CommandPalette
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const paletteInput = screen.getByPlaceholderText("Команда, задача или спецификация...");
    fireEvent.keyDown(paletteInput, { key: "ArrowDown" });
    fireEvent.keyDown(paletteInput, { key: "ArrowUp" });
    fireEvent.keyDown(paletteInput, { key: "Enter" });
    expect(screen.queryByLabelText("Название задачи")).not.toBeInTheDocument();
    expect(screen.getByTestId("create-issue-modal")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("create-issue-modal")).not.toBeInTheDocument();

    // Toggle dark/light theme and back
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    fireEvent.click(screen.getByLabelText("Переключить тему"));
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    fireEvent.click(screen.getByLabelText("Переключить тему"));
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(window.localStorage.getItem("specline-theme")).toBe("light");

    // Hotkey C opens Create Issue modal
    fireEvent.keyDown(window, { key: "c" });
    expect(screen.getByTestId("create-issue-modal")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });

    // G+S hotkey navigates to Specs editor & versions show content (#22)
    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "s" });
    const specArea = await screen.findByLabelText("Текст спецификации");
    expect(specArea).toHaveValue("## Цель\n- [ ] Версионирование\n- [x] Готово");

    fireEvent.change(specArea, { target: { value: "## Цель\nОбновлено" } });
    fireEvent.click(screen.getByText("Сохранить"));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/specs/spec-1",
        expect.objectContaining({ method: "PATCH" })
      );
    });

    // Version history tab displays version snapshot title, summary, and content
    fireEvent.click(screen.getByText(/История версий/));
    expect(await screen.findByText(/v2 — SDD Core/)).toBeInTheDocument();
    expect(screen.getByText("Added checklist")).toBeInTheDocument();

    // G+Y navigates to Cycles, switching cycle filter -> switching project resets cycle filter (#19),
    // and delete failure surfaces error toast (#21)
    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "y" });
    const delCycleBtn = await screen.findByLabelText("Удалить цикл");
    fireEvent.click(delCycleBtn);
    expect(await screen.findByRole("alert")).toHaveTextContent("Cycle locked");
    fireEvent.click(screen.getByText("OK"));

    fireEvent.click(screen.getByText("Задачи", { selector: "button.btn" }));
    // Switch to Beta project -> cycle filter from proj-1 must reset so Beta task is visible
    fireEvent.click(screen.getByText("BETA · Beta Project"));
    expect(await screen.findByText("Beta task")).toBeInTheDocument();
  });

  it("handles inline code inside markdown links, NUL collisions, XSS, Shift+G chords, and palette arrow navigation", async () => {
    const { renderMarkdown } = await import("./utils/markdown");

    // Inline code inside link label must render <code> inside <a> without leaking NUL tokens
    const linkedCode = renderMarkdown("[`renderMarkdown`](https://example.com)");
    expect(linkedCode).toContain('<a href="https://example.com"');
    expect(linkedCode).toContain("<code>renderMarkdown</code></a>");
    expect(linkedCode).not.toContain("\u0000");

    // Literal NUL token in user text must not be substituted with stashed HTML
    const nulInput = renderMarkdown("[a](https://a.com) \u0000T0\u0000");
    expect(nulInput.match(/<a /g)?.length).toBe(1);

    // XSS vectors must remain escaped
    const xss = renderMarkdown('<script>alert(1)</script> [click](javascript:alert(1))');
    expect(xss).not.toContain("<script>");
    expect(xss).not.toContain("<a ");

    render(<App />);
    await screen.findByText("Implement MCP");

    // Shift key pressed between g and S must not cancel the G+S chord
    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "Shift" });
    fireEvent.keyDown(window, { key: "S", shiftKey: true });
    expect(await screen.findByLabelText("Текст спецификации")).toBeInTheDocument();

    // CommandPalette supports ArrowDown + Enter to run the second action
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const paletteInput = screen.getByPlaceholderText("Команда, задача или спецификация...");
    fireEvent.keyDown(paletteInput, { key: "ArrowDown" });
    fireEvent.keyDown(paletteInput, { key: "Enter" });
    expect(screen.getByRole("dialog", { name: "Новый проект" })).toBeInTheDocument();
  });
});
