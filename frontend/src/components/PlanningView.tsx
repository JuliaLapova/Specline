import { useEffect, useState } from "react";
import { Plus, RotateCcw, Trash2 } from "lucide-react";
import { api } from "../api";
import type { ArchiveData, Cycle, CycleStatus, Label, Milestone, Project } from "../types";

export function CyclesView({
  projects,
  activeProjectId,
  cycles,
  onRefresh,
  onSelectCycleFilter,
  onError,
}: {
  projects: Project[];
  activeProjectId: string | null;
  cycles: Cycle[];
  onRefresh: () => Promise<void>;
  onSelectCycleFilter: (cycleId: string) => void;
  onError: (m: string) => void;
}) {
  const [name, setName] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [status, setStatus] = useState<CycleStatus>("active");
  const [projectId, setProjectId] = useState(activeProjectId ?? projects[0]?.id ?? "");

  useEffect(() => {
    if (activeProjectId) {
      setProjectId(activeProjectId);
    } else if (!projects.some((p) => p.id === projectId)) {
      setProjectId(projects[0]?.id ?? "");
    }
  }, [activeProjectId, projects, projectId]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    const validSelected = projects.some((p) => p.id === projectId) ? projectId : "";
    const pid = activeProjectId || validSelected || projects[0]?.id;
    if (!pid || !name.trim()) return;
    try {
      await api.createCycle({
        project_id: pid,
        name: name.trim(),
        start_date: startDate || null,
        end_date: endDate || null,
        status,
      });
      setName("");
      setStartDate("");
      setEndDate("");
      await onRefresh();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Ошибка создания цикла");
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <form onSubmit={handleCreate} className="filter-bar">
        <input
          className="input"
          placeholder="Название цикла (напр., Цикл 1)"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        {!activeProjectId && projects.length > 1 && (
          <select className="select" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.key}
              </option>
            ))}
          </select>
        )}
        <input
          className="input"
          type="date"
          value={startDate}
          onChange={(e) => setStartDate(e.target.value)}
          aria-label="Дата начала"
        />
        <input
          className="input"
          type="date"
          value={endDate}
          onChange={(e) => setEndDate(e.target.value)}
          aria-label="Дата окончания"
        />
        <select
          className="select"
          value={status}
          onChange={(e) => setStatus(e.target.value as CycleStatus)}
        >
          <option value="upcoming">Предстоящий</option>
          <option value="active">Активный</option>
          <option value="completed">Завершён</option>
        </select>
        <button type="submit" className="btn btn-primary btn-sm" disabled={projects.length === 0}>
          <Plus size={13} /> Создать цикл
        </button>
      </form>

      <div className="cards-grid">
        {cycles.map((c) => (
          <div key={c.id} className="panel-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <strong>{c.name}</strong>
              <span className="badge">{c.status}</span>
            </div>
            <div className="issue-key">
              {c.project_key}
              {c.start_date ? ` · ${c.start_date}` : ""}
              {c.end_date ? ` → ${c.end_date}` : ""}
            </div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${c.progress_percent}%` }} />
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
              <span>
                Выполнено: {c.completed_issues} / {c.total_issues} ({c.progress_percent}%)
              </span>
              <div style={{ display: "flex", gap: 6 }}>
                <button className="btn btn-sm" onClick={() => onSelectCycleFilter(c.id)}>
                  Задачи
                </button>
                <button
                  className="btn btn-sm btn-danger"
                  onClick={() =>
                    void api
                      .deleteCycle(c.id)
                      .then(onRefresh)
                      .catch((err) =>
                        onError(err instanceof Error ? err.message : "Ошибка удаления цикла")
                      )
                  }
                  aria-label="Удалить цикл"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            </div>
          </div>
        ))}
        {cycles.length === 0 && <div className="empty-state">Циклов пока нет.</div>}
      </div>
    </div>
  );
}

export function MilestonesView({
  projects,
  activeProjectId,
  milestones,
  onRefresh,
  onSelectMilestoneFilter,
  onError,
}: {
  projects: Project[];
  activeProjectId: string | null;
  milestones: Milestone[];
  onRefresh: () => Promise<void>;
  onSelectMilestoneFilter: (milestoneId: string) => void;
  onError: (m: string) => void;
}) {
  const [name, setName] = useState("");
  const [targetDate, setTargetDate] = useState("");
  const [projectId, setProjectId] = useState(activeProjectId ?? projects[0]?.id ?? "");

  useEffect(() => {
    if (activeProjectId) {
      setProjectId(activeProjectId);
    } else if (!projects.some((p) => p.id === projectId)) {
      setProjectId(projects[0]?.id ?? "");
    }
  }, [activeProjectId, projects, projectId]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    const validSelected = projects.some((p) => p.id === projectId) ? projectId : "";
    const pid = activeProjectId || validSelected || projects[0]?.id;
    if (!pid || !name.trim()) return;
    try {
      await api.createMilestone({
        project_id: pid,
        name: name.trim(),
        target_date: targetDate || null,
      });
      setName("");
      setTargetDate("");
      await onRefresh();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Ошибка создания вехи");
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <form onSubmit={handleCreate} className="filter-bar">
        <input
          className="input"
          placeholder="Название вехи (напр., Релиз MVP)"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        {!activeProjectId && projects.length > 1 && (
          <select className="select" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.key}
              </option>
            ))}
          </select>
        )}
        <input
          className="input"
          type="date"
          value={targetDate}
          onChange={(e) => setTargetDate(e.target.value)}
          aria-label="Целевая дата"
        />
        <button type="submit" className="btn btn-primary btn-sm" disabled={projects.length === 0}>
          <Plus size={13} /> Создать веху
        </button>
      </form>

      <div className="cards-grid">
        {milestones.map((m) => (
          <div key={m.id} className="panel-card">
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <strong>{m.name}</strong>
              <span className="issue-key">{m.target_date ?? "Без даты"}</span>
            </div>
            <div className="issue-key">{m.project_key}</div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${m.progress_percent}%` }} />
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
              <span>
                Выполнено: {m.completed_issues} / {m.total_issues} ({m.progress_percent}%)
              </span>
              <div style={{ display: "flex", gap: 6 }}>
                <button className="btn btn-sm" onClick={() => onSelectMilestoneFilter(m.id)}>
                  Задачи
                </button>
                <button
                  className="btn btn-sm btn-danger"
                  onClick={() =>
                    void api
                      .deleteMilestone(m.id)
                      .then(onRefresh)
                      .catch((err) =>
                        onError(err instanceof Error ? err.message : "Ошибка удаления вехи")
                      )
                  }
                  aria-label="Удалить веху"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            </div>
          </div>
        ))}
        {milestones.length === 0 && <div className="empty-state">Вех пока нет.</div>}
      </div>
    </div>
  );
}

export function LabelsView({
  labels,
  onRefresh,
  onError,
}: {
  labels: Label[];
  onRefresh: () => Promise<void>;
  onError: (m: string) => void;
}) {
  const [name, setName] = useState("");
  const [color, setColor] = useState("#6366f1");

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    try {
      await api.createLabel({ name: name.trim(), color });
      setName("");
      await onRefresh();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Ошибка создания метки");
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <form onSubmit={handleCreate} className="filter-bar">
        <input
          className="input"
          placeholder="Название метки (напр., mcp, bug)"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <input
          type="color"
          value={color}
          onChange={(e) => setColor(e.target.value)}
          aria-label="Цвет метки"
        />
        <button type="submit" className="btn btn-primary btn-sm">
          <Plus size={13} /> Добавить метку
        </button>
      </form>

      <div className="cards-grid">
        {labels.map((l) => (
          <div
            key={l.id}
            className="panel-card"
            style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}
          >
            <span className="badge" style={{ borderColor: l.color, color: l.color }}>
              {l.name}
            </span>
            <button
              className="btn btn-sm btn-danger"
              onClick={() =>
                void api
                  .deleteLabel(l.id)
                  .then(onRefresh)
                  .catch((err) =>
                    onError(err instanceof Error ? err.message : "Ошибка удаления метки")
                  )
              }
              aria-label="Удалить метку"
            >
              <Trash2 size={12} />
            </button>
          </div>
        ))}
        {labels.length === 0 && <div className="empty-state">Меток пока нет.</div>}
      </div>
    </div>
  );
}

export function ArchiveView({
  archive,
  onRefresh,
  onError,
}: {
  archive: ArchiveData;
  onRefresh: () => Promise<void>;
  onError: (m: string) => void;
}) {
  async function restore(kind: "project" | "spec" | "issue", id: string) {
    try {
      if (kind === "project") await api.restoreProject(id);
      if (kind === "spec") await api.restoreSpec(id);
      if (kind === "issue") await api.restoreIssue(id);
      await onRefresh();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Ошибка восстановления");
    }
  }

  const total = archive.projects.length + archive.specs.length + archive.issues.length;
  if (total === 0) {
    return <div className="empty-state">Архив пуст — удалённые элементы появятся здесь.</div>;
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {archive.projects.length > 0 && (
        <div className="list-group">
          <div className="list-group-header">Архивные проекты ({archive.projects.length})</div>
          {archive.projects.map((p) => (
            <div key={p.id} className="list-row">
              <span>
                <span className="issue-key">{p.key}</span> {p.name}
              </span>
              <button className="btn btn-sm" onClick={() => void restore("project", p.id)}>
                <RotateCcw size={12} /> Восстановить
              </button>
            </div>
          ))}
        </div>
      )}
      {archive.specs.length > 0 && (
        <div className="list-group">
          <div className="list-group-header">Архивные спецификации ({archive.specs.length})</div>
          {archive.specs.map((s) => (
            <div key={s.id} className="list-row">
              <span>
                <span className="issue-key">
                  {s.project_key} v{s.current_version}
                </span>{" "}
                {s.title}
              </span>
              <button className="btn btn-sm" onClick={() => void restore("spec", s.id)}>
                <RotateCcw size={12} /> Восстановить
              </button>
            </div>
          ))}
        </div>
      )}
      {archive.issues.length > 0 && (
        <div className="list-group">
          <div className="list-group-header">Архивные задачи ({archive.issues.length})</div>
          {archive.issues.map((i) => (
            <div key={i.id} className="list-row">
              <span>
                <span className="issue-key">{i.key}</span> {i.title}
              </span>
              <button className="btn btn-sm" onClick={() => void restore("issue", i.id)}>
                <RotateCcw size={12} /> Восстановить
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
