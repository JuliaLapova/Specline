export type SpecStatus = "draft" | "review" | "approved" | "in_progress" | "done";
export type IssueStatus = "backlog" | "todo" | "in_progress" | "in_review" | "done" | "canceled";
export type IssuePriority = "no_priority" | "urgent" | "high" | "medium" | "low";
export type CycleStatus = "upcoming" | "active" | "completed";
export type NavSection = "specs" | "issues" | "cycles" | "milestones" | "labels" | "archive";
export type IssuesViewMode = "kanban" | "list";
export type ThemeMode = "dark" | "light";

export interface Project {
  id: string;
  key: string;
  name: string;
  description: string;
  color: string;
  issue_counter: number;
  spec_count?: number;
  issue_count?: number;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
}

export interface Spec {
  id: string;
  project_id: string;
  project_key: string;
  project_name: string;
  title: string;
  status: SpecStatus;
  content: string;
  current_version: number;
  linked_issues_count: number;
  outdated_issues_count: number;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
}

export interface SpecVersion {
  id: string;
  spec_id: string;
  version: number;
  title: string;
  content: string;
  status: SpecStatus;
  summary: string;
  created_at: string;
}

export interface Label {
  id: string;
  name: string;
  color: string;
  created_at?: string;
}

export interface IssueLinkRef {
  id: string;
  key: string;
  title: string;
  status: IssueStatus;
}

export interface Issue {
  id: string;
  project_id: string;
  project_key: string;
  project_name: string;
  key: string;
  title: string;
  description: string;
  status: IssueStatus;
  priority: IssuePriority;
  position: number;
  parent_id: string | null;
  parent_key: string | null;
  spec_id: string | null;
  spec_title: string | null;
  spec_status: SpecStatus | null;
  spec_section: string | null;
  spec_version_synced: number | null;
  spec_current_version: number | null;
  spec_outdated: boolean;
  cycle_id: string | null;
  cycle_name: string | null;
  milestone_id: string | null;
  milestone_name: string | null;
  labels: Label[];
  blocks: IssueLinkRef[];
  blocked_by: IssueLinkRef[];
  sub_issues_count: number;
  sub_issues_done_count: number;
  sub_issues?: Issue[];
  comments_count: number;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
}

export interface CommentItem {
  id: string;
  entity_type: "issue" | "spec";
  entity_id: string;
  author: string;
  body: string;
  created_at: string;
  updated_at: string;
}

export interface Cycle {
  id: string;
  project_id: string;
  project_key: string;
  project_name: string;
  name: string;
  description: string;
  start_date: string | null;
  end_date: string | null;
  status: CycleStatus;
  total_issues: number;
  completed_issues: number;
  active_issues: number;
  progress_percent: number;
  created_at: string;
  updated_at: string;
}

export interface Milestone {
  id: string;
  project_id: string;
  project_key: string;
  project_name: string;
  name: string;
  description: string;
  target_date: string | null;
  total_issues: number;
  completed_issues: number;
  progress_percent: number;
  created_at: string;
  updated_at: string;
}

export interface ArchivedSpec {
  id: string;
  project_id: string;
  project_key: string;
  project_name: string;
  title: string;
  status: SpecStatus;
  content: string;
  current_version: number;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
}

export interface ArchivedIssue {
  id: string;
  project_id: string;
  project_key: string;
  project_name: string;
  key: string;
  title: string;
  description: string;
  status: IssueStatus;
  priority: IssuePriority;
  position: number;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
}

export interface ArchiveData {
  projects: Project[];
  specs: ArchivedSpec[];
  issues: ArchivedIssue[];
}

export const SPEC_STATUS_LABELS: Record<SpecStatus, string> = {
  draft: "Черновик",
  review: "На согласовании",
  approved: "Утверждена",
  in_progress: "В работе",
  done: "Завершена",
};

export const ISSUE_STATUS_ORDER: IssueStatus[] = [
  "backlog",
  "todo",
  "in_progress",
  "in_review",
  "done",
  "canceled",
];

export const ISSUE_STATUS_LABELS: Record<IssueStatus, string> = {
  backlog: "Backlog",
  todo: "Todo",
  in_progress: "In Progress",
  in_review: "In Review",
  done: "Done",
  canceled: "Canceled",
};

export const PRIORITY_LABELS: Record<IssuePriority, string> = {
  no_priority: "Без приоритета",
  urgent: "Urgent",
  high: "High",
  medium: "Medium",
  low: "Low",
};

export const PRIORITY_ORDER: IssuePriority[] = [
  "urgent",
  "high",
  "medium",
  "low",
  "no_priority",
];
