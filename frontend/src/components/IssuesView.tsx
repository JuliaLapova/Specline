import { useState } from "react";
import {
  AlertTriangle,
  GitBranch,
  LayoutGrid,
  List,
  Lock,
  MessageSquare,
  Plus,
} from "lucide-react";
import type {
  Cycle,
  Issue,
  IssuePriority,
  IssueStatus,
  IssuesViewMode,
  Label,
  Milestone,
  Spec,
} from "../types";
import { ISSUE_STATUS_LABELS, ISSUE_STATUS_ORDER, PRIORITY_LABELS, PRIORITY_ORDER } from "../types";

export interface IssueFilters {
  q: string;
  priority: string;
  labelId: string;
  specId: string;
  cycleId: string;
  milestoneId: string;
  outdatedOnly: boolean;
}

interface IssuesViewProps {
  issues: Issue[];
  specs: Spec[];
  labels: Label[];
  cycles: Cycle[];
  milestones: Milestone[];
  viewMode: IssuesViewMode;
  onChangeViewMode: (m: IssuesViewMode) => void;
  filters: IssueFilters;
  onChangeFilters: (next: IssueFilters) => void;
  onOpenIssue: (issueId: string) => void;
  onMoveIssue: (issueId: string, status: IssueStatus) => Promise<void>;
  onOpenCreateIssue: () => void;
}

export function IssuesView({
  issues,
  specs,
  labels,
  cycles,
  milestones,
  viewMode,
  onChangeViewMode,
  filters,
  onChangeFilters,
  onOpenIssue,
  onMoveIssue,
  onOpenCreateIssue,
}: IssuesViewProps) {
  const [draggedId, setDraggedId] = useState<string | null>(null);
  const [dragOverStatus, setDragOverStatus] = useState<IssueStatus | null>(null);

  const hasActiveFilters = Boolean(
    filters.q.trim() ||
      filters.priority ||
      filters.labelId ||
      filters.specId ||
      filters.cycleId ||
      filters.milestoneId ||
      filters.outdatedOnly
  );

  const filtered = issues.filter((iss) => {
    if (filters.priority && iss.priority !== filters.priority) return false;
    if (filters.labelId && !iss.labels.some((l) => l.id === filters.labelId)) return false;
    if (filters.specId && iss.spec_id !== filters.specId) return false;
    if (filters.cycleId && iss.cycle_id !== filters.cycleId) return false;
    if (filters.milestoneId && iss.milestone_id !== filters.milestoneId) return false;
    if (filters.outdatedOnly && !iss.spec_outdated) return false;
    if (filters.q.trim()) {
      const q = filters.q.trim().toLowerCase();
      const hay = `${iss.key} ${iss.title} ${iss.description}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  function renderBadges(iss: Issue) {
    return (
      <div className="issue-card-meta">
        {iss.spec_outdated && (
          <span className="badge badge-outdated">
            <AlertTriangle size={11} /> Спека v{iss.spec_current_version} (была v
            {iss.spec_version_synced})
          </span>
        )}
        {!iss.spec_outdated && iss.spec_title && (
          <span className="badge">Спека: {iss.spec_title}</span>
        )}
        {iss.blocked_by.length > 0 && (
          <span className="badge" title="Заблокирована">
            <Lock size={11} /> {iss.blocked_by.map((b) => b.key).join(", ")}
          </span>
        )}
        {iss.sub_issues_count > 0 && (
          <span className="badge">
            <GitBranch size={11} /> {iss.sub_issues_done_count}/{iss.sub_issues_count}
          </span>
        )}
        {iss.comments_count > 0 && (
          <span className="badge">
            <MessageSquare size={11} /> {iss.comments_count}
          </span>
        )}
        {iss.labels.map((lbl) => (
          <span
            key={lbl.id}
            className="badge"
            style={{ borderColor: lbl.color, color: lbl.color }}
          >
            {lbl.name}
          </span>
        ))}
      </div>
    );
  }

  return (
    <div>
      <div className="filter-bar">
        <div className="segmented" role="group" aria-label="Режим отображения задач">
          <button
            className={viewMode === "kanban" ? "active" : ""}
            onClick={() => onChangeViewMode("kanban")}
          >
            <LayoutGrid size={12} /> Канбан
          </button>
          <button
            className={viewMode === "list" ? "active" : ""}
            onClick={() => onChangeViewMode("list")}
          >
            <List size={12} /> Список
          </button>
        </div>

        <input
          className="input"
          style={{ width: 200 }}
          placeholder="Поиск задач..."
          value={filters.q}
          onChange={(e) => onChangeFilters({ ...filters, q: e.target.value })}
        />

        <select
          className="select"
          aria-label="Фильтр по приоритету"
          value={filters.priority}
          onChange={(e) => onChangeFilters({ ...filters, priority: e.target.value })}
        >
          <option value="">Все приоритеты</option>
          {PRIORITY_ORDER.map((p: IssuePriority) => (
            <option key={p} value={p}>
              {PRIORITY_LABELS[p]}
            </option>
          ))}
        </select>

        <select
          className="select"
          aria-label="Фильтр по метке"
          value={filters.labelId}
          onChange={(e) => onChangeFilters({ ...filters, labelId: e.target.value })}
        >
          <option value="">Все метки</option>
          {labels.map((l) => (
            <option key={l.id} value={l.id}>
              {l.name}
            </option>
          ))}
        </select>

        <select
          className="select"
          aria-label="Фильтр по спецификации"
          value={filters.specId}
          onChange={(e) => onChangeFilters({ ...filters, specId: e.target.value })}
        >
          <option value="">Все спецификации</option>
          {specs.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title}
            </option>
          ))}
        </select>

        {cycles.length > 0 && (
          <select
            className="select"
            aria-label="Фильтр по циклу"
            value={filters.cycleId}
            onChange={(e) => onChangeFilters({ ...filters, cycleId: e.target.value })}
          >
            <option value="">Все циклы</option>
            {cycles.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        )}

        {milestones.length > 0 && (
          <select
            className="select"
            aria-label="Фильтр по вехе"
            value={filters.milestoneId}
            onChange={(e) => onChangeFilters({ ...filters, milestoneId: e.target.value })}
          >
            <option value="">Все вехи</option>
            {milestones.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        )}

        <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5 }}>
          <input
            type="checkbox"
            checked={filters.outdatedOnly}
            onChange={(e) => onChangeFilters({ ...filters, outdatedOnly: e.target.checked })}
          />
          Устаревшая спека
        </label>

        {hasActiveFilters && (
          <button
            className="btn btn-sm"
            onClick={() =>
              onChangeFilters({
                q: "",
                priority: "",
                labelId: "",
                specId: "",
                cycleId: "",
                milestoneId: "",
                outdatedOnly: false,
              })
            }
          >
            Сбросить фильтры
          </button>
        )}

        <button
          className="btn btn-primary btn-sm"
          style={{ marginLeft: "auto" }}
          onClick={onOpenCreateIssue}
        >
          <Plus size={13} /> Новая задача <span className="kbd">C</span>
        </button>
      </div>

      {viewMode === "kanban" ? (
        <div className="kanban-board" data-testid="kanban-board">
          {ISSUE_STATUS_ORDER.map((status) => {
            const colIssues = filtered.filter((i) => i.status === status);
            return (
              <div
                key={status}
                data-testid={`kanban-col-${status}`}
                className={`kanban-col ${dragOverStatus === status ? "drag-over" : ""}`}
                onDragOver={(e) => {
                  const hasIssuePayload =
                    draggedId !== null ||
                    Array.from(e.dataTransfer?.types ?? []).includes("application/x-specline-issue");
                  if (!hasIssuePayload) return;
                  e.preventDefault();
                  setDragOverStatus(status);
                }}
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                    setDragOverStatus((prev) => (prev === status ? null : prev));
                  }
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  const transferred =
                    e.dataTransfer.getData("application/x-specline-issue") ||
                    draggedId ||
                    "";
                  const validIssue = issues.find((item) => item.id === transferred);
                  setDragOverStatus(null);
                  setDraggedId(null);
                  if (validIssue && validIssue.status !== status) {
                    void onMoveIssue(validIssue.id, status);
                  }
                }}
              >
                <div className="kanban-col-header">
                  <span>{ISSUE_STATUS_LABELS[status]}</span>
                  <span className="badge">{colIssues.length}</span>
                </div>
                {colIssues.map((iss) => (
                  <div
                    key={iss.id}
                    data-testid={`issue-card-${iss.key}`}
                    className="issue-card"
                    role="button"
                    tabIndex={0}
                    draggable
                    onDragStart={(e) => {
                      setDraggedId(iss.id);
                      e.dataTransfer.setData("application/x-specline-issue", iss.id);
                      e.dataTransfer.setData("text/plain", iss.id);
                    }}
                    onDragEnd={() => {
                      setDraggedId(null);
                      setDragOverStatus(null);
                    }}
                    onClick={() => onOpenIssue(iss.id)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onOpenIssue(iss.id);
                      }
                    }}
                  >
                    <div className="issue-card-top">
                      <span className="issue-key">{iss.key}</span>
                      <span
                        className={`priority-dot priority-${iss.priority}`}
                        title={PRIORITY_LABELS[iss.priority]}
                      />
                    </div>
                    <div className="issue-card-title">{iss.title}</div>
                    {renderBadges(iss)}
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      ) : (
        <div className="issue-list" data-testid="issue-list-view">
          {ISSUE_STATUS_ORDER.map((status) => {
            const group = filtered.filter((i) => i.status === status);
            if (group.length === 0) return null;
            return (
              <div key={status} className="list-group">
                <div className="list-group-header">
                  <span>{ISSUE_STATUS_LABELS[status]}</span>
                  <span className="issue-key">{group.length}</span>
                </div>
                {group.map((iss) => (
                  <div
                    key={iss.id}
                    className="list-row"
                    role="button"
                    tabIndex={0}
                    onClick={() => onOpenIssue(iss.id)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onOpenIssue(iss.id);
                      }
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
                      <span className={`priority-dot priority-${iss.priority}`} />
                      <span className="issue-key">{iss.key}</span>
                      <span style={{ fontWeight: 550 }}>{iss.title}</span>
                    </div>
                    {renderBadges(iss)}
                  </div>
                ))}
              </div>
            );
          })}
          {filtered.length === 0 && (
            <div className="empty-state">Задач по текущим фильтрам не найдено.</div>
          )}
        </div>
      )}
    </div>
  );
}
