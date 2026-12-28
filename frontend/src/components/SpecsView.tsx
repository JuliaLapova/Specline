import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Archive, Download, History, Plus, Save } from "lucide-react";
import { api } from "../api";
import type { CommentItem, Issue, Project, Spec, SpecStatus, SpecVersion } from "../types";
import { SPEC_STATUS_LABELS } from "../types";
import { renderMarkdown } from "../utils/markdown";

interface SpecsViewProps {
  projects: Project[];
  activeProjectId: string | null;
  specs: Spec[];
  issues: Issue[];
  selectedSpecId: string | null;
  onSelectSpec: (id: string | null) => void;
  onRefresh: () => Promise<void>;
  onOpenIssue: (issueId: string) => void;
  onCreateIssueFromSpec: (spec: Spec) => void;
  onError: (msg: string) => void;
}

const DEFAULT_SPEC_TEMPLATE = `## Цель

Опишите, что и для кого меняется.

## Требования

- [ ] Требование 1
- [ ] Требование 2

## Ограничения (Не трогаем)

- Что остаётся вне рамок этой спецификации.

## Критерии приёмки

- Как проверяем готовность.
`;

export function SpecsView({
  projects,
  activeProjectId,
  specs,
  issues,
  selectedSpecId,
  onSelectSpec,
  onRefresh,
  onOpenIssue,
  onCreateIssueFromSpec,
  onError,
}: SpecsViewProps) {
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [query, setQuery] = useState("");
  const [creating, setCreating] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newProjectId, setNewProjectId] = useState(activeProjectId ?? projects[0]?.id ?? "");

  const selected = specs.find((s) => s.id === selectedSpecId) ?? specs[0] ?? null;
  const selectedIdRef = useRef<string | null>(selected?.id ?? null);
  selectedIdRef.current = selected?.id ?? null;
  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;
  const [editTitle, setEditTitle] = useState("");
  const [editStatus, setEditStatus] = useState<SpecStatus>("draft");
  const [editContent, setEditContent] = useState("");
  const [summary, setSummary] = useState("");
  const [editorMode, setEditorMode] = useState<"split" | "edit" | "preview">("split");
  const [subTab, setSubTab] = useState<"linked" | "versions" | "comments">("linked");
  const [versions, setVersions] = useState<SpecVersion[]>([]);
  const [comments, setComments] = useState<CommentItem[]>([]);
  const [commentBody, setCommentBody] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (activeProjectId) {
      setNewProjectId(activeProjectId);
    } else if (!projects.some((p) => p.id === newProjectId)) {
      setNewProjectId(projects[0]?.id ?? "");
    }
  }, [activeProjectId, projects, newProjectId]);

  useEffect(() => {
    let cancelled = false;
    setVersions([]);
    setComments([]);
    setCommentBody("");
    if (selected) {
      setEditTitle(selected.title);
      setEditStatus(selected.status);
      setEditContent(selected.content);
      setSummary("");
      const specId = selected.id;
      void api
        .listSpecVersions(specId)
        .then((v) => {
          if (!cancelled) setVersions(v);
        })
        .catch((err) => {
          if (!cancelled) {
            setVersions([]);
            onErrorRef.current(err instanceof Error ? err.message : "Не удалось загрузить историю версий");
          }
        });
      void api
        .listComments("spec", specId)
        .then((c) => {
          if (!cancelled) setComments(c);
        })
        .catch((err) => {
          if (!cancelled) {
            setComments([]);
            onErrorRef.current(err instanceof Error ? err.message : "Не удалось загрузить комментарии");
          }
        });
    }
    return () => {
      cancelled = true;
    };
  }, [selected?.id, selected?.current_version, selected?.updated_at]);

  const filteredSpecs = specs.filter((s) => {
    if (statusFilter && s.status !== statusFilter) return false;
    if (query.trim()) {
      const q = query.trim().toLowerCase();
      if (!s.title.toLowerCase().includes(q) && !s.content.toLowerCase().includes(q)) return false;
    }
    return true;
  });

  const linkedIssues = selected ? issues.filter((i) => i.spec_id === selected.id) : [];
  const hasLinkedActiveIssues = linkedIssues.some(
    (i) => i.status === "backlog" || i.status === "todo" || i.status === "in_progress" || i.status === "in_review"
  );
  const latestSnapshotLocked =
    selected != null &&
    versions[0]?.spec_id === selected.id &&
    (versions[0]?.status === "approved" ||
      versions[0]?.status === "in_progress" ||
      versions[0]?.status === "done");
  const willIncrementVersion =
    selected != null &&
    (selected.status === "approved" ||
      selected.status === "in_progress" ||
      selected.status === "done" ||
      editStatus === "approved" ||
      editStatus === "in_progress" ||
      latestSnapshotLocked ||
      hasLinkedActiveIssues) &&
    (editTitle.trim() !== selected.title || editContent !== selected.content);

  async function handleCreateSpec(e: React.FormEvent) {
    e.preventDefault();
    const validSelected = projects.some((p) => p.id === newProjectId) ? newProjectId : "";
    const pid = activeProjectId || validSelected || projects[0]?.id;
    if (!pid || !newTitle.trim()) return;
    try {
      const created = await api.createSpec({
        project_id: pid,
        title: newTitle.trim(),
        content: DEFAULT_SPEC_TEMPLATE,
        status: "draft",
      });
      setNewTitle("");
      setCreating(false);
      await onRefresh();
      onSelectSpec(created.id);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Не удалось создать спецификацию");
    }
  }

  async function handleSave() {
    if (!selected) return;
    if (!editTitle.trim()) {
      onError("Название спецификации не может быть пустым");
      return;
    }
    const specId = selected.id;
    setSaving(true);
    try {
      await api.updateSpec(specId, {
        title: editTitle.trim(),
        content: editContent,
        status: editStatus,
        summary: summary.trim() || undefined,
      });
      if (selectedIdRef.current === specId) {
        setSummary("");
      }
      await onRefresh();
      const freshVersions = await api.listSpecVersions(specId).catch(() => null);
      if (freshVersions && selectedIdRef.current === specId) {
        setVersions(freshVersions);
      }
    } catch (err) {
      onError(err instanceof Error ? err.message : "Ошибка сохранения спецификации");
    } finally {
      setSaving(false);
    }
  }

  async function handleArchiveSpec() {
    if (!selected) return;
    const specId = selected.id;
    try {
      await api.deleteSpec(specId);
      if (selectedIdRef.current === specId) {
        onSelectSpec(null);
      }
      await onRefresh();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Ошибка архивации спецификации");
    }
  }

  async function handleAddComment(e: React.FormEvent) {
    e.preventDefault();
    if (!selected || !commentBody.trim()) return;
    const specId = selected.id;
    try {
      await api.addComment({
        entity_type: "spec",
        entity_id: specId,
        author: "user",
        body: commentBody.trim(),
      });
      if (selectedIdRef.current !== specId) return;
      setCommentBody("");
      const freshComments = await api.listComments("spec", specId);
      if (selectedIdRef.current === specId) {
        setComments(freshComments);
      }
    } catch (err) {
      onError(err instanceof Error ? err.message : "Не удалось добавить комментарий");
    }
  }

  return (
    <div className="specs-layout">
      <div className="specs-list-pane">
        <div style={{ display: "flex", gap: 6 }}>
          <input
            className="input"
            style={{ flex: 1, minWidth: 0 }}
            placeholder="Поиск спецификаций..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button
            className="btn btn-primary btn-sm"
            onClick={() => setCreating((v) => !v)}
            disabled={projects.length === 0}
            title="Новая спецификация"
          >
            <Plus size={14} />
          </button>
        </div>

        <select
          className="select"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Фильтр по статусу спецификации"
        >
          <option value="">Все статусы</option>
          {(Object.keys(SPEC_STATUS_LABELS) as SpecStatus[]).map((st) => (
            <option key={st} value={st}>
              {SPEC_STATUS_LABELS[st]}
            </option>
          ))}
        </select>

        {creating && (
          <form onSubmit={handleCreateSpec} className="panel-card" style={{ padding: 10 }}>
            <input
              className="input"
              placeholder="Название спецификации"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              autoFocus
            />
            {!activeProjectId && projects.length > 1 && (
              <select
                className="select"
                value={newProjectId}
                onChange={(e) => setNewProjectId(e.target.value)}
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.key} — {p.name}
                  </option>
                ))}
              </select>
            )}
            <div style={{ display: "flex", gap: 6 }}>
              <button type="submit" className="btn btn-primary btn-sm">
                Создать
              </button>
              <button type="button" className="btn btn-sm" onClick={() => setCreating(false)}>
                Отмена
              </button>
            </div>
          </form>
        )}

        {filteredSpecs.length === 0 ? (
          <div className="empty-state" style={{ padding: 18 }}>
            Спецификаций пока нет.
          </div>
        ) : (
          filteredSpecs.map((spec) => (
            <button
              key={spec.id}
              className={`spec-list-item ${selected?.id === spec.id ? "active" : ""}`}
              onClick={() => onSelectSpec(spec.id)}
            >
              <div style={{ display: "flex", justifyContent: "space-between", gap: 6 }}>
                <span className="issue-key">
                  {spec.project_key} · v{spec.current_version}
                </span>
                <span className={`badge badge-status-${spec.status}`}>
                  {SPEC_STATUS_LABELS[spec.status]}
                </span>
              </div>
              <div style={{ fontWeight: 550 }}>{spec.title}</div>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <span className="badge">Задач: {spec.linked_issues_count}</span>
                {spec.outdated_issues_count > 0 && (
                  <span className="badge badge-outdated">
                    <AlertTriangle size={11} /> Устарело: {spec.outdated_issues_count}
                  </span>
                )}
              </div>
            </button>
          ))
        )}
      </div>

      <div className="spec-detail-pane">
        {!selected ? (
          <div className="empty-state">
            Выберите спецификацию слева или создайте первую для Spec-Driven Development.
          </div>
        ) : (
          <>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
              <input
                className="input"
                style={{ flex: 1, minWidth: 220, fontSize: 15, fontWeight: 600 }}
                value={editTitle}
                onChange={(e) => setEditTitle(e.target.value)}
                aria-label="Название спецификации"
              />
              <select
                className="select"
                value={editStatus}
                onChange={(e) => setEditStatus(e.target.value as SpecStatus)}
                aria-label="Статус спецификации"
              >
                {(Object.keys(SPEC_STATUS_LABELS) as SpecStatus[]).map((st) => (
                  <option key={st} value={st}>
                    {SPEC_STATUS_LABELS[st]}
                  </option>
                ))}
              </select>
              <span className="badge">v{selected.current_version}</span>
              <a
                className="btn btn-sm"
                href={api.exportSpecUrl(selected.id)}
                download
                style={{ textDecoration: "none" }}
              >
                <Download size={13} /> .md
              </a>
              <button className="btn btn-sm btn-danger" onClick={handleArchiveSpec}>
                <Archive size={13} /> В архив
              </button>
            </div>

            {willIncrementVersion && (
              <div className="outdated-banner">
                <span>
                  Правка утверждённой спецификации создаст <strong>v{selected.current_version + 1}</strong>{" "}
                  и пометит незавершённые связанные задачи как требующие актуализации.
                </span>
                <input
                  className="input"
                  style={{ width: 220 }}
                  placeholder="Что изменилось? (опц.)"
                  value={summary}
                  onChange={(e) => setSummary(e.target.value)}
                />
              </div>
            )}

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <div className="segmented">
                <button
                  className={editorMode === "split" ? "active" : ""}
                  onClick={() => setEditorMode("split")}
                >
                  Split
                </button>
                <button
                  className={editorMode === "edit" ? "active" : ""}
                  onClick={() => setEditorMode("edit")}
                >
                  Markdown
                </button>
                <button
                  className={editorMode === "preview" ? "active" : ""}
                  onClick={() => setEditorMode("preview")}
                >
                  Превью
                </button>
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <button className="btn btn-sm" onClick={() => onCreateIssueFromSpec(selected)}>
                  <Plus size={13} /> Задача из спеки
                </button>
                <button
                  className="btn btn-primary btn-sm"
                  onClick={handleSave}
                  disabled={saving}
                >
                  <Save size={13} /> {saving ? "Сохранение..." : "Сохранить"}
                </button>
              </div>
            </div>

            <div className={editorMode === "split" ? "spec-split" : ""}>
              {editorMode !== "preview" && (
                <textarea
                  className="textarea"
                  rows={14}
                  value={editContent}
                  onChange={(e) => setEditContent(e.target.value)}
                  aria-label="Текст спецификации"
                />
              )}
              {editorMode !== "edit" && (
                <div
                  className="md-preview"
                  style={{ minHeight: 260 }}
                  dangerouslySetInnerHTML={{ __html: renderMarkdown(editContent) }}
                />
              )}
            </div>

            <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12 }}>
              <div className="segmented" style={{ marginBottom: 10 }}>
                <button
                  className={subTab === "linked" ? "active" : ""}
                  onClick={() => setSubTab("linked")}
                >
                  Связанные задачи ({linkedIssues.length})
                </button>
                <button
                  className={subTab === "versions" ? "active" : ""}
                  onClick={() => setSubTab("versions")}
                >
                  <History size={12} /> История версий ({versions.length})
                </button>
                <button
                  className={subTab === "comments" ? "active" : ""}
                  onClick={() => setSubTab("comments")}
                >
                  Комментарии ({comments.length})
                </button>
              </div>

              {subTab === "linked" && (
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  {linkedIssues.length === 0 ? (
                    <div className="issue-key">Пока нет задач, привязанных к этой спецификации.</div>
                  ) : (
                    linkedIssues.map((iss) => (
                      <div
                        key={iss.id}
                        className="list-row"
                        role="button"
                        tabIndex={0}
                        style={{
                          border: "1px solid var(--border)",
                          borderRadius: 7,
                          background: "var(--bg-panel)",
                        }}
                        onClick={() => onOpenIssue(iss.id)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            onOpenIssue(iss.id);
                          }
                        }}
                      >
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <span className="issue-key">{iss.key}</span>
                          <span>{iss.title}</span>
                          {iss.spec_section && <span className="badge">{iss.spec_section}</span>}
                        </div>
                        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                          {iss.spec_outdated && (
                            <span className="badge badge-outdated">
                              Спека v{iss.spec_current_version} (была v{iss.spec_version_synced})
                            </span>
                          )}
                          <span className="badge">{iss.status}</span>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              )}

              {subTab === "versions" && (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {versions.map((ver) => (
                    <details key={ver.id} className="panel-card" style={{ padding: 10 }}>
                      <summary style={{ cursor: "pointer" }}>
                        <span
                          style={{
                            display: "inline-flex",
                            width: "calc(100% - 18px)",
                            justifyContent: "space-between",
                            alignItems: "center",
                            gap: 8,
                            verticalAlign: "middle",
                          }}
                        >
                          <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                            <strong>
                              v{ver.version} — {ver.title}
                            </strong>
                            <span className={`badge badge-status-${ver.status}`}>
                              {SPEC_STATUS_LABELS[ver.status]}
                            </span>
                          </span>
                          <span className="issue-key">{ver.created_at}</span>
                        </span>
                      </summary>
                      {ver.summary && (
                        <div style={{ color: "var(--text-muted)", fontSize: 12, marginTop: 6 }}>
                          {ver.summary}
                        </div>
                      )}
                      <div
                        className="md-preview"
                        style={{ marginTop: 8 }}
                        dangerouslySetInnerHTML={{ __html: renderMarkdown(ver.content) }}
                      />
                    </details>
                  ))}
                </div>
              )}

              {subTab === "comments" && (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {comments.map((c) => (
                    <div key={c.id} className="panel-card" style={{ padding: 10 }}>
                      <div style={{ display: "flex", justifyContent: "space-between" }}>
                        <strong>{c.author}</strong>
                        <span className="issue-key">{c.created_at}</span>
                      </div>
                      <div
                        className="md-preview"
                        style={{ border: "none", padding: 0, background: "transparent" }}
                        dangerouslySetInnerHTML={{ __html: renderMarkdown(c.body) }}
                      />
                    </div>
                  ))}
                  <form onSubmit={handleAddComment} style={{ display: "flex", gap: 8 }}>
                    <input
                      className="input"
                      style={{ flex: 1 }}
                      placeholder="Добавить комментарий к спецификации..."
                      value={commentBody}
                      onChange={(e) => setCommentBody(e.target.value)}
                    />
                    <button type="submit" className="btn btn-primary btn-sm">
                      Отправить
                    </button>
                  </form>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
