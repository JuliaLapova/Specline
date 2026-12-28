import type {
  ArchiveData,
  CommentItem,
  Cycle,
  CycleStatus,
  Issue,
  IssuePriority,
  IssueStatus,
  Label,
  Milestone,
  Project,
  Spec,
  SpecStatus,
  SpecVersion,
} from "./types";

function formatErrorDetail(raw: unknown, fallback: string): string {
  if (typeof raw === "string" && raw.trim()) return raw;
  if (Array.isArray(raw)) {
    const parts = raw
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object") {
          const obj = item as { msg?: unknown; loc?: unknown };
          const loc = Array.isArray(obj.loc) ? obj.loc.filter((x) => x !== "body").join(".") : "";
          const msg = typeof obj.msg === "string" ? obj.msg : "";
          if (loc && msg) return `${loc}: ${msg}`;
          if (msg) return msg;
        }
        return "";
      })
      .filter(Boolean);
    if (parts.length > 0) return parts.join("; ");
  }
  return fallback;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(url, {
    ...init,
    headers,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = (await res.json()) as { detail?: unknown };
      if (data.detail !== undefined) {
        detail = formatErrorDetail(data.detail, detail);
      }
    } catch {
      // ignore parse failure
    }
    throw new Error(detail);
  }
  const contentType = res.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    return (await res.json()) as T;
  }
  return (await res.text()) as unknown as T;
}

function buildQuery(params: Record<string, string | boolean | undefined | null>): string {
  const usp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "" && v !== false) {
      usp.set(k, String(v));
    }
  }
  const qs = usp.toString();
  return qs ? `?${qs}` : "";
}

export const api = {
  // Projects
  listProjects: () => request<Project[]>("/api/projects"),
  createProject: (body: { key: string; name: string; description?: string; color?: string }) =>
    request<Project>("/api/projects", { method: "POST", body: JSON.stringify(body) }),
  deleteProject: (id: string) => request<Project>(`/api/projects/${id}`, { method: "DELETE" }),
  restoreProject: (id: string) => request<Project>(`/api/projects/${id}/restore`, { method: "POST" }),

  // Specs
  listSpecs: (params: { project_id?: string | null; status?: string; q?: string } = {}) =>
    request<Spec[]>(`/api/specs${buildQuery(params)}`),
  getSpec: (id: string) => request<Spec>(`/api/specs/${id}`),
  createSpec: (body: { project_id: string; title: string; content?: string; status?: SpecStatus }) =>
    request<Spec>("/api/specs", { method: "POST", body: JSON.stringify(body) }),
  updateSpec: (
    id: string,
    body: { title?: string; content?: string; status?: SpecStatus; summary?: string }
  ) => request<Spec>(`/api/specs/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteSpec: (id: string) => request<Spec>(`/api/specs/${id}`, { method: "DELETE" }),
  restoreSpec: (id: string) => request<Spec>(`/api/specs/${id}/restore`, { method: "POST" }),
  listSpecVersions: (id: string) => request<SpecVersion[]>(`/api/specs/${id}/versions`),
  exportSpecUrl: (id: string) => `/api/specs/${id}/export`,

  // Issues
  listIssues: (
    params: {
      project_id?: string | null;
      status?: string;
      priority?: string;
      label_id?: string;
      spec_id?: string;
      cycle_id?: string;
      milestone_id?: string;
      outdated_only?: boolean;
      q?: string;
    } = {}
  ) => request<Issue[]>(`/api/issues${buildQuery(params)}`),
  getIssue: (idOrKey: string) => request<Issue>(`/api/issues/${encodeURIComponent(idOrKey)}`),
  createIssue: (body: {
    project_id: string;
    title: string;
    description?: string;
    status?: IssueStatus;
    priority?: IssuePriority;
    parent_id?: string | null;
    spec_id?: string | null;
    spec_section?: string | null;
    cycle_id?: string | null;
    milestone_id?: string | null;
    label_ids?: string[];
  }) => request<Issue>("/api/issues", { method: "POST", body: JSON.stringify(body) }),
  updateIssue: (
    idOrKey: string,
    body: Partial<{
      title: string;
      description: string;
      status: IssueStatus;
      priority: IssuePriority;
      position: number;
      parent_id: string | null;
      spec_id: string | null;
      spec_section: string | null;
      cycle_id: string | null;
      milestone_id: string | null;
      label_ids: string[];
    }>
  ) =>
    request<Issue>(`/api/issues/${encodeURIComponent(idOrKey)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  ackSpecUpdate: (idOrKey: string) =>
    request<Issue>(`/api/issues/${encodeURIComponent(idOrKey)}/ack-spec`, { method: "POST" }),
  deleteIssue: (idOrKey: string) =>
    request<Issue>(`/api/issues/${encodeURIComponent(idOrKey)}`, { method: "DELETE" }),
  restoreIssue: (idOrKey: string) =>
    request<Issue>(`/api/issues/${encodeURIComponent(idOrKey)}/restore`, { method: "POST" }),

  // Dependencies
  addDependency: (blocker_id: string, blocked_id: string) =>
    request<{ blocker_id: string; blocked_id: string }>("/api/dependencies", {
      method: "POST",
      body: JSON.stringify({ blocker_id, blocked_id }),
    }),
  removeDependency: (blocker_id: string, blocked_id: string) =>
    request<{ removed: boolean }>(
      `/api/dependencies${buildQuery({ blocker_id, blocked_id })}`,
      { method: "DELETE" }
    ),

  // Labels
  listLabels: () => request<Label[]>("/api/labels"),
  createLabel: (body: { name: string; color: string }) =>
    request<Label>("/api/labels", { method: "POST", body: JSON.stringify(body) }),
  deleteLabel: (id: string) => request<{ deleted: boolean }>(`/api/labels/${id}`, { method: "DELETE" }),

  // Comments
  listComments: (entity_type: "issue" | "spec", entity_id: string) =>
    request<CommentItem[]>(`/api/comments${buildQuery({ entity_type, entity_id })}`),
  addComment: (body: {
    entity_type: "issue" | "spec";
    entity_id: string;
    author?: string;
    body: string;
  }) => request<CommentItem>("/api/comments", { method: "POST", body: JSON.stringify(body) }),

  // Cycles
  listCycles: (project_id?: string | null) =>
    request<Cycle[]>(`/api/cycles${buildQuery({ project_id })}`),
  createCycle: (body: {
    project_id: string;
    name: string;
    description?: string;
    start_date?: string | null;
    end_date?: string | null;
    status?: CycleStatus;
  }) => request<Cycle>("/api/cycles", { method: "POST", body: JSON.stringify(body) }),
  updateCycle: (
    id: string,
    body: Partial<{
      name: string;
      description: string;
      start_date: string | null;
      end_date: string | null;
      status: CycleStatus;
    }>
  ) => request<Cycle>(`/api/cycles/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteCycle: (id: string) => request<{ deleted: boolean }>(`/api/cycles/${id}`, { method: "DELETE" }),

  // Milestones
  listMilestones: (project_id?: string | null) =>
    request<Milestone[]>(`/api/milestones${buildQuery({ project_id })}`),
  createMilestone: (body: {
    project_id: string;
    name: string;
    description?: string;
    target_date?: string | null;
  }) => request<Milestone>("/api/milestones", { method: "POST", body: JSON.stringify(body) }),
  deleteMilestone: (id: string) =>
    request<{ deleted: boolean }>(`/api/milestones/${id}`, { method: "DELETE" }),

  // Archive
  listArchive: () => request<ArchiveData>("/api/archive"),
};
