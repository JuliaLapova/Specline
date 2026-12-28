import { useCallback, useEffect, useRef, useState } from "react";
import {
  Archive,
  FileText,
  Flag,
  FolderPlus,
  Kanban,
  Moon,
  Plus,
  RefreshCw,
  Search,
  Sun,
  Tag,
} from "lucide-react";
import { api } from "./api";
import { CommandPalette } from "./components/CommandPalette";
import { IssueDetailModal } from "./components/IssueDetailModal";
import { IssuesView, type IssueFilters } from "./components/IssuesView";
import { ArchiveView, CyclesView, LabelsView, MilestonesView } from "./components/PlanningView";
import { SpecsView } from "./components/SpecsView";
import type {
  ArchiveData,
  Cycle,
  Issue,
  IssuePriority,
  IssueStatus,
  IssuesViewMode,
  Label,
  Milestone,
  NavSection,
  Project,
  Spec,
  ThemeMode,
} from "./types";
import { ISSUE_STATUS_LABELS, ISSUE_STATUS_ORDER, PRIORITY_LABELS, PRIORITY_ORDER } from "./types";

const EMPTY_FILTERS: IssueFilters = {
  q: "",
  priority: "",
  labelId: "",
  specId: "",
  cycleId: "",
  milestoneId: "",
  outdatedOnly: false,
};

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable;
}

export function App() {
  const [theme, setTheme] = useState<ThemeMode>(() => {
    const saved = window.localStorage.getItem("specline-theme");
    return saved === "dark" ? "dark" : "light";
  });
  const [section, setSection] = useState<NavSection>("issues");
  const [viewMode, setViewMode] = useState<IssuesViewMode>("kanban");
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [specs, setSpecs] = useState<Spec[]>([]);
  const [allSpecs, setAllSpecs] = useState<Spec[]>([]);
  const [issues, setIssues] = useState<Issue[]>([]);
  const [labels, setLabels] = useState<Label[]>([]);
  const [cycles, setCycles] = useState<Cycle[]>([]);
  const [milestones, setMilestones] = useState<Milestone[]>([]);
  const [archive, setArchive] = useState<ArchiveData>({ projects: [], specs: [], issues: [] });

  const [selectedSpecId, setSelectedSpecId] = useState<string | null>(null);
  const [openIssueId, setOpenIssueId] = useState<string | null>(null);
  const [filters, setFilters] = useState<IssueFilters>(EMPTY_FILTERS);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [createProjectOpen, setCreateProjectOpen] = useState(false);
  const [createIssueOpen, setCreateIssueOpen] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Create Project form state
  const [projKey, setProjKey] = useState("");
  const [projName, setProjName] = useState("");
  const [projDesc, setProjDesc] = useState("");
  const [projColor, setProjColor] = useState("#5e6ad2");

  // Create Issue form state
  const [newIssueProjectId, setNewIssueProjectId] = useState("");
  const [newIssueTitle, setNewIssueTitle] = useState("");
  const [newIssueDesc, setNewIssueDesc] = useState("");
  const [newIssueStatus, setNewIssueStatus] = useState<IssueStatus>("todo");
  const [newIssuePriority, setNewIssuePriority] = useState<IssuePriority>("medium");
  const [newIssueSpecId, setNewIssueSpecId] = useState("");
  const [newIssueSection, setNewIssueSection] = useState("");

  const gPrefixTimeRef = useRef<number>(0);
  const refreshSeqRef = useRef<number>(0);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    window.localStorage.setItem("specline-theme", theme);
  }, [theme]);

  const selectProject = useCallback((projectId: string | null) => {
    setActiveProjectId(projectId);
    setFilters((prev) => ({
      ...prev,
      specId: "",
      cycleId: "",
      milestoneId: "",
    }));
  }, []);

  const refreshAll = useCallback(async () => {
    const seq = ++refreshSeqRef.current;
    try {
      const [p, s, allS, i, l, c, m, a] = await Promise.all([
        api.listProjects(),
        api.listSpecs({ project_id: activeProjectId }),
        activeProjectId ? api.listSpecs() : Promise.resolve<Spec[] | null>(null),
        api.listIssues({ project_id: activeProjectId }),
        api.listLabels(),
        api.listCycles(activeProjectId),
        api.listMilestones(activeProjectId),
        api.listArchive(),
      ]);
      if (seq !== refreshSeqRef.current) return;
      setProjects(p);
      setSpecs(s);
      setAllSpecs(allS ?? s);
      setIssues(i);
      setLabels(l);
      setCycles(c);
      setMilestones(m);
      setArchive(a);
      setFilters((prev) => {
        const nextSpec = prev.specId && !s.some((sp) => sp.id === prev.specId) ? "" : prev.specId;
        const nextLabel = prev.labelId && !l.some((lb) => lb.id === prev.labelId) ? "" : prev.labelId;
        const nextCycle = prev.cycleId && !c.some((cy) => cy.id === prev.cycleId) ? "" : prev.cycleId;
        const nextMilestone =
          prev.milestoneId && !m.some((ml) => ml.id === prev.milestoneId) ? "" : prev.milestoneId;
        if (
          nextSpec === prev.specId &&
          nextLabel === prev.labelId &&
          nextCycle === prev.cycleId &&
          nextMilestone === prev.milestoneId
        ) {
          return prev;
        }
        return {
          ...prev,
          specId: nextSpec,
          labelId: nextLabel,
          cycleId: nextCycle,
          milestoneId: nextMilestone,
        };
      });
    } catch (err) {
      if (seq !== refreshSeqRef.current) return;
      setErrorMsg(err instanceof Error ? err.message : "Ошибка загрузки данных");
    }
  }, [activeProjectId]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  const openCreateIssueModal = useCallback(
    (prefillSpec?: Spec) => {
      const pid = prefillSpec?.project_id ?? activeProjectId ?? projects[0]?.id ?? "";
      setNewIssueProjectId(pid);
      setNewIssueTitle("");
      setNewIssueDesc("");
      setNewIssueStatus("todo");
      setNewIssuePriority("medium");
      setNewIssueSpecId(prefillSpec?.id ?? "");
      setNewIssueSection("");
      setCreateIssueOpen(true);
    },
    [activeProjectId, projects]
  );

  // Global Linear-style keyboard shortcuts: Ctrl+K, C, G+B/S/Y/M/A, Esc
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
        return;
      }
      if (e.key === "Escape") {
        if (paletteOpen) {
          setPaletteOpen(false);
          return;
        }
        setOpenIssueId(null);
        setCreateIssueOpen(false);
        setCreateProjectOpen(false);
        return;
      }
      if (
        paletteOpen ||
        openIssueId !== null ||
        createIssueOpen ||
        createProjectOpen ||
        isTypingTarget(e.target) ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey
      ) {
        return;
      }
      if (e.key === "Shift" || e.key === "Control" || e.key === "Alt" || e.key === "Meta") {
        return;
      }
      const key = e.key.toLowerCase();
      const now = Date.now();
      if (now - gPrefixTimeRef.current < 800) {
        gPrefixTimeRef.current = 0;
        if (key === "b") setSection("issues");
        else if (key === "s") setSection("specs");
        else if (key === "y") setSection("cycles");
        else if (key === "m") setSection("milestones");
        else if (key === "a") setSection("archive");
        return;
      }
      if (key === "g") {
        gPrefixTimeRef.current = now;
        return;
      }
      if (key === "c") {
        e.preventDefault();
        openCreateIssueModal();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [openCreateIssueModal, paletteOpen, openIssueId, createIssueOpen, createProjectOpen]);

  async function handleCreateProject(e: React.FormEvent) {
    e.preventDefault();
    if (!projKey.trim() || !projName.trim()) return;
    try {
      const created = await api.createProject({
        key: projKey.trim(),
        name: projName.trim(),
        description: projDesc.trim(),
        color: projColor,
      });
      setProjKey("");
      setProjName("");
      setProjDesc("");
      setCreateProjectOpen(false);
      selectProject(created.id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Не удалось создать проект");
    }
  }

  const activeProjectIdRef = useRef<string | null>(activeProjectId);
  activeProjectIdRef.current = activeProjectId;

  const closeAllModals = useCallback(() => {
    setOpenIssueId(null);
    setCreateIssueOpen(false);
    setCreateProjectOpen(false);
  }, []);

  async function handleArchiveActiveProject() {
    const targetId = activeProjectId;
    if (!targetId) return;
    try {
      await api.deleteProject(targetId);
      if (activeProjectIdRef.current === targetId) {
        selectProject(null);
      } else {
        await refreshAll();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Не удалось архивировать проект");
    }
  }

  async function handleCreateIssue(e: React.FormEvent) {
    e.preventDefault();
    const pid = newIssueProjectId || activeProjectId || projects[0]?.id;
    if (!pid || !newIssueTitle.trim()) return;
    try {
      await api.createIssue({
        project_id: pid,
        title: newIssueTitle.trim(),
        description: newIssueDesc,
        status: newIssueStatus,
        priority: newIssuePriority,
        spec_id: newIssueSpecId || null,
        spec_section: newIssueSpecId ? newIssueSection.trim() || null : null,
      });
      setCreateIssueOpen(false);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Не удалось создать задачу");
    }
  }

  async function handleMoveIssue(issueId: string, status: IssueStatus) {
    try {
      await api.updateIssue(issueId, { status });
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Не удалось переместить задачу");
    }
  }

  const totalOutdated = issues.filter((i) => i.spec_outdated).length;
  const archiveCount = archive.projects.length + archive.specs.length + archive.issues.length;
  const activeProject = projects.find((p) => p.id === activeProjectId) ?? null;

  const sectionTitles: Record<NavSection, string> = {
    specs: "Спецификации (SDD)",
    issues: "Задачи",
    cycles: "Циклы (Спринты)",
    milestones: "Вехи (Milestones)",
    labels: "Метки",
    archive: "Архив",
  };

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-row">
          <div className="brand">
            <img className="brand-mark" src="/icons/icon.svg" alt="" />
            <span>Specline</span>
          </div>
          <button
            className="btn btn-ghost"
            onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
            aria-label="Переключить тему"
            title="Переключить тёмную/светлую тему"
          >
            {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
          </button>
        </div>

        <button className="cmd-trigger" onClick={() => setPaletteOpen(true)}>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Search size={13} /> Команды и поиск
          </span>
          <span className="kbd">Ctrl K</span>
        </button>

        <div className="sidebar-section-label">Рабочее пространство</div>
        <nav className="nav-list">
          <button
            className={`nav-item ${section === "specs" ? "active" : ""}`}
            onClick={() => setSection("specs")}
          >
            <span className="nav-item-left">
              <FileText size={14} /> <span>Спецификации</span>
            </span>
            {totalOutdated > 0 && <span className="badge badge-outdated">{totalOutdated}</span>}
          </button>
          <button
            className={`nav-item ${section === "issues" ? "active" : ""}`}
            onClick={() => setSection("issues")}
          >
            <span className="nav-item-left">
              <Kanban size={14} /> <span>Задачи</span>
            </span>
            <span className="issue-key">{issues.length}</span>
          </button>
          <button
            className={`nav-item ${section === "cycles" ? "active" : ""}`}
            onClick={() => setSection("cycles")}
          >
            <span className="nav-item-left">
              <RefreshCw size={14} /> <span>Циклы</span>
            </span>
          </button>
          <button
            className={`nav-item ${section === "milestones" ? "active" : ""}`}
            onClick={() => setSection("milestones")}
          >
            <span className="nav-item-left">
              <Flag size={14} /> <span>Вехи</span>
            </span>
          </button>
          <button
            className={`nav-item ${section === "labels" ? "active" : ""}`}
            onClick={() => setSection("labels")}
          >
            <span className="nav-item-left">
              <Tag size={14} /> <span>Метки</span>
            </span>
          </button>
          <button
            className={`nav-item ${section === "archive" ? "active" : ""}`}
            onClick={() => setSection("archive")}
          >
            <span className="nav-item-left">
              <Archive size={14} /> <span>Архив</span>
            </span>
            {archiveCount > 0 && <span className="issue-key">{archiveCount}</span>}
          </button>
        </nav>

        <div className="sidebar-section-label">
          <span>Проекты</span>
          <button
            className="btn-ghost"
            onClick={() => setCreateProjectOpen(true)}
            aria-label="Создать проект"
            title="Новый проект"
          >
            <FolderPlus size={13} />
          </button>
        </div>
        <div className="nav-list" style={{ overflow: "auto" }}>
          <button
            className={`nav-item ${activeProjectId === null ? "active" : ""}`}
            onClick={() => selectProject(null)}
          >
            <span className="nav-item-left">
              <span>Все проекты</span>
            </span>
          </button>
          {projects.map((p) => (
            <button
              key={p.id}
              className={`nav-item ${activeProjectId === p.id ? "active" : ""}`}
              onClick={() => selectProject(p.id)}
            >
              <span className="nav-item-left">
                <span className="project-dot" style={{ background: p.color }} />
                <span>
                  {p.key} · {p.name}
                </span>
              </span>
            </button>
          ))}
        </div>

        <div className="sidebar-footer">
          <span className="issue-key">MCP: /mcp</span>
          <span className="issue-key">v0.1</span>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="topbar-title">
            <span>{sectionTitles[section]}</span>
            {activeProject && (
              <>
                <span className="badge">
                  {activeProject.key} — {activeProject.name}
                </span>
                <button
                  className="btn btn-sm btn-danger"
                  onClick={() => void handleArchiveActiveProject()}
                  title="Отправить проект в архив"
                >
                  <Archive size={12} /> В архив
                </button>
              </>
            )}
          </div>
          <div className="topbar-actions">
            {projects.length === 0 ? (
              <button className="btn btn-primary btn-sm" onClick={() => setCreateProjectOpen(true)}>
                <Plus size={13} /> Создать первый проект
              </button>
            ) : (
              <button className="btn btn-sm" onClick={() => openCreateIssueModal()}>
                <Plus size={13} /> Задача
              </button>
            )}
          </div>
        </header>

        <div className="content-scroll">
          {section === "specs" && (
            <SpecsView
              projects={projects}
              activeProjectId={activeProjectId}
              specs={specs}
              issues={issues}
              selectedSpecId={selectedSpecId}
              onSelectSpec={setSelectedSpecId}
              onRefresh={refreshAll}
              onOpenIssue={setOpenIssueId}
              onCreateIssueFromSpec={(spec) => openCreateIssueModal(spec)}
              onError={setErrorMsg}
            />
          )}
          {section === "issues" && (
            <IssuesView
              issues={issues}
              specs={specs}
              labels={labels}
              cycles={cycles}
              milestones={milestones}
              viewMode={viewMode}
              onChangeViewMode={setViewMode}
              filters={filters}
              onChangeFilters={setFilters}
              onOpenIssue={setOpenIssueId}
              onMoveIssue={handleMoveIssue}
              onOpenCreateIssue={() => openCreateIssueModal()}
            />
          )}
          {section === "cycles" && (
            <CyclesView
              projects={projects}
              activeProjectId={activeProjectId}
              cycles={cycles}
              onRefresh={refreshAll}
              onSelectCycleFilter={(cycleId) => {
                setFilters({ ...EMPTY_FILTERS, cycleId });
                setSection("issues");
              }}
              onError={setErrorMsg}
            />
          )}
          {section === "milestones" && (
            <MilestonesView
              projects={projects}
              activeProjectId={activeProjectId}
              milestones={milestones}
              onRefresh={refreshAll}
              onSelectMilestoneFilter={(milestoneId) => {
                setFilters({ ...EMPTY_FILTERS, milestoneId });
                setSection("issues");
              }}
              onError={setErrorMsg}
            />
          )}
          {section === "labels" && (
            <LabelsView labels={labels} onRefresh={refreshAll} onError={setErrorMsg} />
          )}
          {section === "archive" && (
            <ArchiveView archive={archive} onRefresh={refreshAll} onError={setErrorMsg} />
          )}
        </div>
      </main>

      {openIssueId && (
        <IssueDetailModal
          issueId={openIssueId}
          allIssues={issues}
          specs={allSpecs}
          labels={labels}
          cycles={cycles}
          milestones={milestones}
          onClose={() => setOpenIssueId(null)}
          onRefresh={refreshAll}
          onOpenIssue={setOpenIssueId}
          onError={setErrorMsg}
        />
      )}

      {createProjectOpen && (
        <div className="modal-backdrop" onClick={() => setCreateProjectOpen(false)}>
          <form
            className="modal"
            style={{ width: "min(440px, 100%)" }}
            role="dialog"
            aria-label="Новый проект"
            onClick={(e) => e.stopPropagation()}
            onSubmit={handleCreateProject}
          >
            <h3 style={{ margin: 0 }}>Новый проект</h3>
            <div className="field">
              <label>Ключ (например, SPEC)</label>
              <input
                className="input"
                value={projKey}
                onChange={(e) => setProjKey(e.target.value.toUpperCase())}
                placeholder="SPEC"
                autoFocus
                required
              />
            </div>
            <div className="field">
              <label>Название</label>
              <input
                className="input"
                value={projName}
                onChange={(e) => setProjName(e.target.value)}
                placeholder="Specline"
                required
              />
            </div>
            <div className="field">
              <label>Описание</label>
              <input
                className="input"
                value={projDesc}
                onChange={(e) => setProjDesc(e.target.value)}
                placeholder="Краткое описание проекта"
              />
            </div>
            <div className="field">
              <label>Цвет</label>
              <input type="color" value={projColor} onChange={(e) => setProjColor(e.target.value)} />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn" onClick={() => setCreateProjectOpen(false)}>
                Отмена
              </button>
              <button type="submit" className="btn btn-primary">
                Создать проект
              </button>
            </div>
          </form>
        </div>
      )}

      {createIssueOpen && (
        <div className="modal-backdrop" onClick={() => setCreateIssueOpen(false)}>
          <form
            className="modal"
            style={{ width: "min(540px, 100%)" }}
            role="dialog"
            aria-label="Новая задача"
            data-testid="create-issue-modal"
            onClick={(e) => e.stopPropagation()}
            onSubmit={handleCreateIssue}
          >
            <h3 style={{ margin: 0 }}>Новая задача</h3>
            <div className="form-grid">
              <div className="field">
                <label>Проект</label>
                <select
                  className="select"
                  value={newIssueProjectId}
                  onChange={(e) => {
                    setNewIssueProjectId(e.target.value);
                    setNewIssueSpecId("");
                    setNewIssueSection("");
                  }}
                  required
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.key} — {p.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Статус</label>
                <select
                  className="select"
                  value={newIssueStatus}
                  onChange={(e) => setNewIssueStatus(e.target.value as IssueStatus)}
                >
                  {ISSUE_STATUS_ORDER.map((st) => (
                    <option key={st} value={st}>
                      {ISSUE_STATUS_LABELS[st]}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Приоритет</label>
                <select
                  className="select"
                  value={newIssuePriority}
                  onChange={(e) => setNewIssuePriority(e.target.value as IssuePriority)}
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
                  value={newIssueSpecId}
                  onChange={(e) => setNewIssueSpecId(e.target.value)}
                >
                  <option value="">Без спецификации</option>
                  {allSpecs
                    .filter((s) => !newIssueProjectId || s.project_id === newIssueProjectId)
                    .map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.title} (v{s.current_version})
                      </option>
                    ))}
                </select>
              </div>
            </div>
            <div className="field">
              <label>Название</label>
              <input
                className="input"
                value={newIssueTitle}
                onChange={(e) => setNewIssueTitle(e.target.value)}
                placeholder="Что нужно сделать?"
                autoFocus
                required
              />
            </div>
            {newIssueSpecId && (
              <div className="field">
                <label>Раздел спецификации (опционально)</label>
                <input
                  className="input"
                  value={newIssueSection}
                  onChange={(e) => setNewIssueSection(e.target.value)}
                  placeholder="Напр.: Требования"
                />
              </div>
            )}
            <div className="field">
              <label>Описание (Markdown)</label>
              <textarea
                className="textarea"
                rows={4}
                value={newIssueDesc}
                onChange={(e) => setNewIssueDesc(e.target.value)}
              />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn" onClick={() => setCreateIssueOpen(false)}>
                Отмена
              </button>
              <button type="submit" className="btn btn-primary" disabled={projects.length === 0}>
                Создать задачу
              </button>
            </div>
          </form>
        </div>
      )}

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        specs={specs}
        issues={issues}
        theme={theme}
        viewMode={viewMode}
        onNavigate={(nextSection) => {
          closeAllModals();
          setSection(nextSection);
        }}
        onSelectSpec={(specId) => {
          closeAllModals();
          setSelectedSpecId(specId);
        }}
        onOpenIssue={(issueId) => {
          closeAllModals();
          setOpenIssueId(issueId);
        }}
        onCreateIssue={() => {
          closeAllModals();
          openCreateIssueModal();
        }}
        onCreateProject={() => {
          closeAllModals();
          setCreateProjectOpen(true);
        }}
        onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
        onToggleViewMode={() => setViewMode((m) => (m === "kanban" ? "list" : "kanban"))}
      />

      {errorMsg && (
        <div className="error-toast" role="alert">
          <span>{errorMsg}</span>
          <button className="btn btn-sm" onClick={() => setErrorMsg(null)}>
            OK
          </button>
        </div>
      )}
    </div>
  );
}
