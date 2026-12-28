import { useEffect, useRef, useState } from "react";
import type { Issue, IssuesViewMode, NavSection, Spec, ThemeMode } from "../types";

interface CommandItem {
  id: string;
  label: string;
  hint?: string;
  run: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  specs: Spec[];
  issues: Issue[];
  theme: ThemeMode;
  viewMode: IssuesViewMode;
  onNavigate: (section: NavSection) => void;
  onSelectSpec: (specId: string) => void;
  onOpenIssue: (issueId: string) => void;
  onCreateIssue: () => void;
  onCreateProject: () => void;
  onToggleTheme: () => void;
  onToggleViewMode: () => void;
}

export function CommandPalette({
  open,
  onClose,
  specs,
  issues,
  theme,
  viewMode,
  onNavigate,
  onSelectSpec,
  onOpenIssue,
  onCreateIssue,
  onCreateProject,
  onToggleTheme,
  onToggleViewMode,
}: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActiveIndex(0);
    const timer = window.setTimeout(() => inputRef.current?.focus(), 0);
    return () => window.clearTimeout(timer);
  }, [open]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  if (!open) return null;

  const actions: CommandItem[] = [
    {
      id: "new-issue",
      label: "Создать новую задачу",
      hint: "C",
      run: () => {
        onClose();
        onCreateIssue();
      },
    },
    {
      id: "new-project",
      label: "Создать новый проект",
      run: () => {
        onClose();
        onCreateProject();
      },
    },
    {
      id: "toggle-view",
      label: `Переключить вид задач на «${viewMode === "kanban" ? "Список" : "Канбан"}»`,
      run: () => {
        onToggleViewMode();
        onNavigate("issues");
        onClose();
      },
    },
    {
      id: "toggle-theme",
      label: `Переключить тему на ${theme === "dark" ? "светлую" : "тёмную"}`,
      run: () => {
        onToggleTheme();
        onClose();
      },
    },
    { id: "nav-specs", label: "Перейти: Спецификации", hint: "G S", run: () => { onNavigate("specs"); onClose(); } },
    { id: "nav-issues", label: "Перейти: Задачи / Доска", hint: "G B", run: () => { onNavigate("issues"); onClose(); } },
    { id: "nav-cycles", label: "Перейти: Циклы", hint: "G Y", run: () => { onNavigate("cycles"); onClose(); } },
    { id: "nav-milestones", label: "Перейти: Вехи", hint: "G M", run: () => { onNavigate("milestones"); onClose(); } },
    { id: "nav-archive", label: "Перейти: Архив", hint: "G A", run: () => { onNavigate("archive"); onClose(); } },
    ...specs.map((s) => ({
      id: `spec-${s.id}`,
      label: `Спецификация: ${s.title}`,
      hint: `${s.project_key} v${s.current_version}`,
      run: () => {
        onSelectSpec(s.id);
        onNavigate("specs");
        onClose();
      },
    })),
    ...issues.map((i) => ({
      id: `issue-${i.id}`,
      label: `${i.key}: ${i.title}`,
      hint: i.status,
      run: () => {
        onOpenIssue(i.id);
        onClose();
      },
    })),
  ];

  const q = query.trim().toLowerCase();
  const visible = q ? actions.filter((a) => `${a.label} ${a.hint ?? ""}`.toLowerCase().includes(q)) : actions.slice(0, 12);

  const clampedIndex = visible.length > 0 ? Math.min(activeIndex, visible.length - 1) : 0;

  return (
    <div className="modal-backdrop modal-backdrop-palette" onClick={onClose}>
      <div
        className="modal palette-modal"
        role="dialog"
        aria-label="Палитра команд"
        data-testid="command-palette"
        onClick={(e) => e.stopPropagation()}
      >
        <input
          ref={inputRef}
          className="input"
          placeholder="Команда, задача или спецификация..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown" && visible.length > 0) {
              e.preventDefault();
              setActiveIndex((clampedIndex + 1) % visible.length);
            } else if (e.key === "ArrowUp" && visible.length > 0) {
              e.preventDefault();
              setActiveIndex((clampedIndex - 1 + visible.length) % visible.length);
            } else if (e.key === "Enter" && visible[clampedIndex]) {
              e.preventDefault();
              visible[clampedIndex].run();
            }
          }}
        />
        <div style={{ display: "flex", flexDirection: "column", gap: 2, maxHeight: 340, overflow: "auto" }}>
          {visible.length === 0 ? (
            <div className="issue-key" style={{ padding: 12 }}>
              Ничего не найдено
            </div>
          ) : (
            visible.map((item, idx) => (
              <button
                key={item.id}
                className={`palette-item ${idx === clampedIndex ? "active" : ""}`}
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={item.run}
              >
                <span>{item.label}</span>
                {item.hint && <span className="kbd">{item.hint}</span>}
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
