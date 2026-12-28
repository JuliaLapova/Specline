import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Archive, CheckCircle2, Link2, Plus, X } from "lucide-react";
import { api } from "../api";
import type {
  CommentItem,
  Cycle,
  Issue,
  IssuePriority,
  IssueStatus,
  Label,
  Milestone,
  Spec,
} from "../types";
import { ISSUE_STATUS_LABELS, ISSUE_STATUS_ORDER, PRIORITY_LABELS, PRIORITY_ORDER } from "../types";
import { renderMarkdown } from "../utils/markdown";

interface IssueDetailModalProps {
  issueId: string;
  allIssues: Issue[];
  specs: Spec[];
  labels: Label[];
  cycles: Cycle[];
  milestones: Milestone[];
  onClose: () => void;
  onRefresh: () => Promise<void>;
  onOpenIssue: (id: string) => void;
  onError: (msg: string) => void;
}

export function IssueDetailModal({
  issueId,
  allIssues,
  specs,
  labels,
  cycles,
  milestones,
  onClose,
  onRefresh,
  onOpenIssue,
  onError,
}: IssueDetailModalProps) {
  const [issue, setIssue] = useState<Issue | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState<IssueStatus>("todo");
  const [priority, setPriority] = useState<IssuePriority>("no_priority");
  const [specId, setSpecId] = useState("");
  const [specSection, setSpecSection] = useState("");
  const [cycleId, setCycleId] = useState("");
  const [milestoneId, setMilestoneId] = useState("");
  const [selectedLabels, setSelectedLabels] = useState<string[]>([]);
  const [comments, setComments] = useState<CommentItem[]>([]);
  const [commentBody, setCommentBody] = useState("");
  const [subTitle, setSubTitle] = useState("");
  const [blockerId, setBlockerId] = useState("");
  const [descMode, setDescMode] = useState<"edit" | "preview">("edit");
  const loadSeqRef = useRef(0);
  const mountedRef = useRef(true);
  const currentIssueIdRef = useRef(issueId);
  currentIssueIdRef.current = issueId;
  const onCloseRef = useRef(onClose);
  const onErrorRef = useRef(onError);
  onCloseRef.current = onClose;
  onErrorRef.current = onError;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadIssue = useCallback(
    async (preserveDraft = false) => {
      const targetId = issueId;
      if (!mountedRef.current || currentIssueIdRef.current !== targetId) return;
      const seq = ++loadSeqRef.current;
      try {
        const data = await api.getIssue(targetId);
        let freshComments: CommentItem[] = [];
        try {
          freshComments = await api.listComments("issue", data.id);
        } catch (commentsErr) {
          if (mountedRef.current && seq === loadSeqRef.current && currentIssueIdRef.current === targetId) {
            onErrorRef.current(
              commentsErr instanceof Error ? commentsErr.message : "Не удалось загрузить комментарии"
            );
          }
        }
        if (!mountedRef.current || seq !== loadSeqRef.current || currentIssueIdRef.current !== targetId) {
          return;
        }
        setIssue(data);
        if (!preserveDraft) {
          setTitle(data.title);
          setDescription(data.description);
          setStatus(data.status);
          setPriority(data.priority);
          setSpecId(data.spec_id ?? "");
          setSpecSection(data.spec_section ?? "");
          setCycleId(data.cycle_id ?? "");
          setMilestoneId(data.milestone_id ?? "");
          setSelectedLabels(data.labels.map((l) => l.id));
        }
        setComments(freshComments);
      } catch (err) {
        if (!mountedRef.current || seq !== loadSeqRef.current || currentIssueIdRef.current !== targetId) {
          return;
        }
        onErrorRef.current(err instanceof Error ? err.message : "Не удалось загрузить задачу");
        if (!preserveDraft) {
          onCloseRef.current();
        }
      }
    },
    [issueId]
  );

  useEffect(() => {
    setIssue((prev) => (prev && prev.id === issueId ? prev : null));
    setCommentBody("");
    setSubTitle("");
    setBlockerId("");
    setComments([]);
    setDescMode("edit");
    void loadIssue(false);
    return () => {
      loadSeqRef.current += 1;
    };
  }, [issueId, loadIssue]);

  if (!issue) return null;

  const projectSpecs = specs.filter((s) => s.project_id === issue.project_id);
  const linkedSpecArchived = Boolean(specId && !projectSpecs.some((s) => s.id === specId));
  const projectCycles = cycles.filter((c) => c.project_id === issue.project_id);
  const projectMilestones = milestones.filter((m) => m.project_id === issue.project_id);
  const otherIssues = allIssues.filter((i) => i.id !== issue.id);

  async function handleSave() {
    if (!issue) return;
    if (!title.trim()) {
      onError("Название задачи не может быть пустым");
      return;
    }
    const targetId = issue.id;
    try {
      await api.updateIssue(targetId, {
        title: title.trim(),
        description,
        status,
        priority,
        spec_id: specId || null,
        spec_section: specId ? specSection.trim() || null : null,
        cycle_id: cycleId || null,
        milestone_id: milestoneId || null,
        label_ids: selectedLabels,
      });
      await onRefresh();
      if (!mountedRef.current || currentIssueIdRef.current !== targetId) return;
      await loadIssue(false);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Не удалось сохранить задачу");
    }
  }

  async function handleAckSpec() {
    if (!issue) return;
    const targetId = issue.id;
    try {
      await api.ackSpecUpdate(targetId);
      await onRefresh();
      if (!mountedRef.current || currentIssueIdRef.current !== targetId) return;
      await loadIssue(true);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Не удалось актуализировать задачу");
    }
  }

  async function handleCreateSubIssue(e: React.FormEvent) {
    e.preventDefault();
    if (!issue || !subTitle.trim()) return;
    const targetId = issue.id;
    const activeSpecId =
      issue.spec_id && projectSpecs.some((s) => s.id === issue.spec_id) ? issue.spec_id : null;
    try {
      await api.createIssue({
        project_id: issue.project_id,
        parent_id: targetId,
        title: subTitle.trim(),
        spec_id: activeSpecId,
      });
      await onRefresh();
      if (!mountedRef.current || currentIssueIdRef.current !== targetId) return;
      setSubTitle("");
      await loadIssue(true);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Не удалось создать подзадачу");
    }
  }

  async function handleAddBlocker(e: React.FormEvent) {
    e.preventDefault();
    if (!issue || !blockerId) return;
    const targetId = issue.id;
    try {
      await api.addDependency(blockerId, targetId);
      await onRefresh();
      if (!mountedRef.current || currentIssueIdRef.current !== targetId) return;
      setBlockerId("");
      await loadIssue(true);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Не удалось добавить зависимость");
    }
  }

  async function handleRemoveBlocker(bid: string) {
    if (!issue) return;
    const targetId = issue.id;
    try {
      await api.removeDependency(bid, targetId);
      await onRefresh();
      if (!mountedRef.current || currentIssueIdRef.current !== targetId) return;
      await loadIssue(true);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Не удалось удалить зависимость");
    }
  }

  async function handleAddComment(e: React.FormEvent) {
    e.preventDefault();
    if (!issue || !commentBody.trim()) return;
    const targetId = issue.id;
    try {
      await api.addComment({
        entity_type: "issue",
        entity_id: targetId,
        author: "user",
        body: commentBody.trim(),
      });
      await onRefresh();
      if (!mountedRef.current || currentIssueIdRef.current !== targetId) return;
      setCommentBody("");
      await loadIssue(true);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Не удалось отправить комментарий");
    }
  }

  async function handleArchive() {
    if (!issue) return;
    const targetId = issue.id;
    try {
      await api.deleteIssue(targetId);
      await onRefresh();
      if (mountedRef.current && currentIssueIdRef.current === targetId) {
        onClose();
      }
    } catch (err) {
      onError(err instanceof Error ? err.message : "Не удалось архивировать задачу");
    }
  }

  function toggleLabel(id: string) {
    setSelectedLabels((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" role="dialog" aria-label={`Задача ${issue.key}`} onClick={(e) => e.stopPropagation()}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span className="issue-key">{issue.key}</span>
            <span className="badge">{issue.project_name}</span>
            {issue.parent_key && <span className="badge">Родитель: {issue.parent_key}</span>}
          </div>
          <div style={{ display: "flex", gap: 6 }}>
            <button className="btn btn-sm btn-danger" onClick={handleArchive}>
              <Archive size={13} /> В архив
            </button>
            <button className="btn btn-ghost" onClick={onClose} aria-label="Закрыть">
              <X size={16} />
            </button>
          </div>
        </div>

        {issue.spec_outdated && (
          <div className="outdated-banner" data-testid="issue-outdated-banner">
            <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <AlertTriangle size={16} />
              Спецификация «{issue.spec_title}» обновилась до v{issue.spec_current_version} (задача
              синхронизирована с v{issue.spec_version_synced})
            </span>
            <button className="btn btn-primary btn-sm" onClick={handleAckSpec}>
              <CheckCircle2 size={13} /> Актуализировано
            </button>
          </div>
        )}

        <input
          className="input"
          style={{ fontSize: 15.5, fontWeight: 600 }}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          aria-label="Название задачи"
        />

        <div className="form-grid">
          <div className="field">
            <label>Статус</label>
            <select
              className="select"
              value={status}
              onChange={(e) => setStatus(e.target.value as IssueStatus)}
            >
              {ISSUE_STATUS_ORDER.map((s) => (
                <option key={s} value={s}>
                  {ISSUE_STATUS_LABELS[s]}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label>Приоритет</label>
            <select
              className="select"
              value={priority}
              onChange={(e) => setPriority(e.target.value as IssuePriority)}
            >
              {PRIORITY_ORDER.map((p) => (
                <option key={p} value={p}>
                  {PRIORITY_LABELS[p]}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label>Спецификация</label>
            <select
              className="select"
              value={specId}
              onChange={(e) => setSpecId(e.target.value)}
            >
              <option value="">Без спецификации</option>
              {linkedSpecArchived && (
                <option value={specId}>
                  {issue.spec_title ? `${issue.spec_title} (в архиве)` : "Спецификация (в архиве)"}
                </option>
              )}
              {projectSpecs.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title} (v{s.current_version})
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label>Раздел спецификации</label>
            <input
              className="input"
              placeholder="Напр.: Требования"
              value={specSection}
              onChange={(e) => setSpecSection(e.target.value)}
              disabled={!specId}
            />
          </div>

          <div className="field">
            <label>Цикл</label>
            <select className="select" value={cycleId} onChange={(e) => setCycleId(e.target.value)}>
              <option value="">Без цикла</option>
              {projectCycles.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label>Веха (Milestone)</label>
            <select
              className="select"
              value={milestoneId}
              onChange={(e) => setMilestoneId(e.target.value)}
            >
              <option value="">Без вехи</option>
              {projectMilestones.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        {labels.length > 0 && (
          <div className="field">
            <label>Метки</label>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {labels.map((l) => {
                const active = selectedLabels.includes(l.id);
                return (
                  <button
                    key={l.id}
                    type="button"
                    className="badge"
                    style={{
                      borderColor: l.color,
                      color: active ? "#fff" : l.color,
                      background: active ? l.color : "transparent",
                    }}
                    onClick={() => toggleLabel(l.id)}
                  >
                    {l.name}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        <div className="field">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <label>Описание (Markdown)</label>
            <div className="segmented">
              <button
                type="button"
                className={descMode === "edit" ? "active" : ""}
                onClick={() => setDescMode("edit")}
              >
                Редактор
              </button>
              <button
                type="button"
                className={descMode === "preview" ? "active" : ""}
                onClick={() => setDescMode("preview")}
              >
                Превью описания
              </button>
            </div>
          </div>
          {descMode === "edit" ? (
            <textarea
              className="textarea"
              rows={5}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          ) : (
            <div
              className="md-preview"
              data-testid="issue-desc-preview"
              style={{ minHeight: 110 }}
              dangerouslySetInnerHTML={{ __html: renderMarkdown(description) }}
            />
          )}
        </div>

        <div style={{ display: "flex", justifyContent: "flex-end" }}>
          <button className="btn btn-primary" onClick={handleSave}>
            Сохранить изменения
          </button>
        </div>

        {/* Sub-issues */}
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 10 }}>
          <strong style={{ fontSize: 12.5 }}>
            Подзадачи ({issue.sub_issues_done_count}/{issue.sub_issues_count})
          </strong>
          <div style={{ display: "flex", flexDirection: "column", gap: 4, margin: "8px 0" }}>
            {(issue.sub_issues ?? []).map((sub) => (
              <div
                key={sub.id}
                className="list-row"
                role="button"
                tabIndex={0}
                style={{ border: "1px solid var(--border)", borderRadius: 6, padding: "6px 8px" }}
                onClick={() => onOpenIssue(sub.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onOpenIssue(sub.id);
                  }
                }}
              >
                <span>
                  <span className="issue-key">{sub.key}</span> {sub.title}
                </span>
                <span className="badge">{ISSUE_STATUS_LABELS[sub.status]}</span>
              </div>
            ))}
          </div>
          <form onSubmit={handleCreateSubIssue} style={{ display: "flex", gap: 6 }}>
            <input
              className="input"
              style={{ flex: 1 }}
              placeholder="Новая подзадача..."
              value={subTitle}
              onChange={(e) => setSubTitle(e.target.value)}
            />
            <button type="submit" className="btn btn-sm">
              <Plus size={13} /> Добавить
            </button>
          </form>
        </div>

        {/* Dependencies */}
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 10 }}>
          <strong style={{ fontSize: 12.5 }}>
            <Link2 size={12} /> Зависимости
          </strong>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6, margin: "8px 0" }}>
            {issue.blocked_by.map((b) => (
              <span key={b.id} className="badge">
                Заблокирована: {b.key}
                <button
                  type="button"
                  className="btn-ghost"
                  style={{ padding: "0 2px" }}
                  onClick={() => void handleRemoveBlocker(b.id)}
                >
                  ×
                </button>
              </span>
            ))}
            {issue.blocks.map((b) => (
              <span key={b.id} className="badge">
                Блокирует: {b.key}
              </span>
            ))}
          </div>
          <form onSubmit={handleAddBlocker} style={{ display: "flex", gap: 6 }}>
            <select
              className="select"
              style={{ flex: 1 }}
              value={blockerId}
              onChange={(e) => setBlockerId(e.target.value)}
            >
              <option value="">Выбрать блокирующую задачу...</option>
              {otherIssues.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.key} — {o.title}
                </option>
              ))}
            </select>
            <button type="submit" className="btn btn-sm" disabled={!blockerId}>
              Добавить блокер
            </button>
          </form>
        </div>

        {/* Comments */}
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 10 }}>
          <strong style={{ fontSize: 12.5 }}>Комментарии ({comments.length})</strong>
          <div style={{ display: "flex", flexDirection: "column", gap: 6, margin: "8px 0" }}>
            {comments.map((c) => (
              <div key={c.id} className="panel-card" style={{ padding: 9 }}>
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
          </div>
          <form onSubmit={handleAddComment} style={{ display: "flex", gap: 6 }}>
            <input
              className="input"
              style={{ flex: 1 }}
              placeholder="Написать комментарий..."
              value={commentBody}
              onChange={(e) => setCommentBody(e.target.value)}
            />
            <button type="submit" className="btn btn-primary btn-sm">
              Отправить
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
