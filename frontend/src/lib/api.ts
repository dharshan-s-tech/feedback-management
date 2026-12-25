import type { SlaTimers, TicketSla } from './sla';
import { readable } from './text';

export type Archetype = 'admin' | 'business_support' | 'developer' | 'client';
export type SpaceType = 'internal' | 'external';
export type StatusTone = 'info' | 'neutral' | 'warning' | 'danger' | 'success';
export type Severity = 'critical' | 'high' | 'medium' | 'low';

export interface RoleSummary {
  id: string;
  slug: string;
  name: string;
  dashboard_archetype: Archetype;
  ticket_form_mode: Archetype;
  hierarchy_rank: number;
}

export interface UserProfile {
  id: string;
  name: string;
  username?: string | null;
  email: string;
  initials: string;
  seniority: string;
  availability: string;
  shift: string;
  reports_to_id?: string | null;
  reports_to_name?: string | null;
  backup_assignee_id?: string | null;
  backup_assignee_name?: string | null;
  preferences: {
    theme?: 'dark' | 'light';
    column_filters?: Record<string, string[]>;
    notify_on_assign?: boolean;
    notify_on_status_change?: boolean;
    profile?: {
      job_title?: string;
      phone?: string;
      timezone?: string;
      status_note?: string;
    };
  };
  role: RoleSummary;
  permissions: string[];
  has_all_permissions: boolean;
  two_factor: {
    available: boolean;
    enabled: boolean;
    required: boolean;
    setup_required: boolean;
    recovery_codes_left: number;
  };
  teams: Array<{ id: string; name: string; team_type: string; team_role: string }>;
}

export interface ProjectStats {
  total: number;
  open: number;
  blocked: number;
  closed: number;
  needs_translation: number;
  sla_breached: number;
}

export interface ProjectItem {
  id: string;
  project_flag: number | null; // null for clients
  code: string;
  slug: string;
  name: string;
  space_type: SpaceType | null; // null for clients
  client_org_name?: string | null;
  description?: string | null;
  status: string;
  health_summary?: string | null;
  custom_settings: Record<string, unknown>;
  sla_minutes: SlaTimers | null; // null for clients
  stats: ProjectStats;
  teams: Array<{ id: string; name: string; team_type: string }>;
}

export interface ProjectDetail extends ProjectItem {
  recent_meetings: Array<{ id: string; title: string; meeting_date: string; summary: string }>;
  effective_permissions: string[];
  has_all_permissions: boolean;
}

export interface ProjectModuleItem {
  id: string;
  project_id: string;
  name: string;
  description?: string | null;
  visibility: 'all' | 'internal_only';
  default_team_id?: string | null;
  default_assignee_id?: string | null;
  detail_label?: string | null;
  sort_order: number;
  status: 'active' | 'archived';
  created_at: string;
}

export interface ProjectCategoryItem {
  id: string;
  project_id: string;
  name: string;
  description?: string | null;
  visibility: 'all' | 'internal_only';
  default_severity: Severity;
  sort_order: number;
  status: 'active' | 'archived';
  created_at: string;
}

export interface WorkflowStatusItem {
  id: string;
  project_id?: string | null;
  name: string;
  description?: string | null;
  client_label: string;
  tone: StatusTone;
  is_closed: boolean;
  is_aging: boolean;
  requires_deadline: boolean;
  requires_remarks: boolean;
  applies_to_feedback: boolean;
  auto_close_hours?: number | null;
  auto_target_status_name?: string | null;
  sort_order: number;
  status: 'active' | 'archived';
}

/** A reusable text for status updates to clients. */
export interface QuickReply {
  id: string;
  title: string;
  content: string;
}

export interface TicketRow {
  id: string;
  /** Counts the tickets of all projects; clients do not get it. */
  serial_no: number | null;
  ticket_number: string;
  ticket_token: string | null;
  project: { id: string; code: string; slug: string; name: string; space_type: SpaceType | null };
  module: { id: string; name: string } | null;
  category: { id: string; name: string } | null;
  status: {
    id: string;
    name: string;
    raw_name: string;
    client_label: string;
    tone: StatusTone;
    is_closed: boolean;
    is_aging: boolean;
    requires_deadline: boolean;
    requires_remarks: boolean;
  };
  severity: Severity;
  source: string;
  source_label: string;
  raised_by_perspective: string;
  subject: string;
  original_description: string;
  bs_translated_brief?: string | null;
  remarks?: string | null;
  client_status_note?: string | null;
  is_client_visible: boolean;
  is_blocked: boolean;
  reopened_by_client: boolean;
  can_confirm: boolean;
  blocker_reason?: string | null;
  deadline_date?: string | null;
  raised_by_name: string;
  assigned_team_id?: string | null;
  custom_fields?: Record<string, unknown>;
  action_owner: { id: string; name: string; initials: string; email: string } | null;
  routing_preview?: { leader: string; to_emails: string[]; cc_emails: string[] } | null;
  attachments: Array<{
    id: string;
    file_name: string;
    mime_type: string;
    size_bytes: number;
    scan_verdict: string;
    link_url: string | null; // for a file that is stored elsewhere
    is_resolution_proof: boolean;
  }>;
  sla: TicketSla | null; // null for clients
  aging_minutes: number;
  created_at: string;
  updated_at: string;
  comments?: Array<{
    id: string;
    author_name: string;
    author_role_label: string;
    visibility: string;
    visibility_label: string;
    content: string;
    is_clarification_request: boolean;
    can_delete: boolean;
    created_at: string;
  }>;
  meeting_notes?: Array<{
    id: string;
    title: string;
    meeting_date: string;
    summary: string;
  }>;
}

export const API_BASE: string = import.meta.env.VITE_API_BASE_PATH || '/api/v1';

let refreshInFlight: Promise<boolean> | null = null;

// Parallel requests that hit an expired access token share a single refresh call
// Set by AuthProvider: back to the sign-in page when the session is really over, not when the network is
let onSessionEnd = () => {};
export const setSessionEndHandler = (handler: () => void) => {
  onSessionEnd = handler;
};

const refreshSession = (): Promise<boolean> => {
  refreshInFlight ??= fetch(`${API_BASE}/auth/refresh`, { method: 'POST', credentials: 'include' })
    .then((res) => {
      if (res.status === 401) onSessionEnd();
      return res.ok;
    })
    .catch(() => false)
    .finally(() => {
      refreshInFlight = null;
    });
  return refreshInFlight;
};

const NO_REFRESH = ['/auth/login', '/auth/logout', '/auth/refresh', '/auth/register', '/auth/setup', '/auth/forgot-password', '/auth/reset-password', '/auth/verify-email'];

// Fields whose technical name says little; the others are shown as they are, e.g. "client label"
const FIELD_NAMES: Record<string, string> = {
  subject: 'Subject',
  original_description: 'Description',
  bs_translated_brief: 'Team summary',
  client_status_note: 'Status update for the client',
  client_org_name: 'Client organization',
  health_summary: 'Project status',
  space_type: 'Project visibility',
  detail_label: 'Extra ticket field',
  dashboard_archetype: 'Account type',
  ticket_form_mode: 'Ticket form',
  hierarchy_rank: 'Access level',
  slug: 'Identifier',
  auto_close_hours: 'Move on after (hours)',
  polling_interval_seconds: 'Check every (seconds)',
  new_password: 'New password',
};

/** The server's validation messages in everyday words, to be read after the name of the field. */
const inPlainWords = (msg: string): string =>
  /^Value error, /.test(msg)
    ? msg.replace(/^Value error, /, '')
    : msg
        .replace(/^Field required$/, 'is required')
        .replace(/^String should match pattern .*/, 'contains characters or a value that is not allowed')
        .replace(/^Input should be a valid (integer|number).*/, 'must be a number')
        .replace(/^Input should be a valid (date|datetime)\b.*/, 'must be a valid date')
        .replace(/^Input should be a valid UUID.*/, 'is not a valid choice')
        .replace(/^value is not a valid email address.*/, 'is not a valid email address')
        .replace(/^(String|Input|Value|List|Data) should /, 'must ')
        .replace(/ items? after validation, not \d+$/, ' entries');

const errorDetail = (body: unknown, fallback: string): string => {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .filter((d: { msg?: string }) => d?.msg)
      .map((d: { msg: string; loc?: Array<string | number> }) => {
        // loc is e.g. ["body", "client_label"]: name the field, or nobody knows which one is meant
        const field = d.loc?.filter((part) => typeof part === 'string').slice(1).pop();
        const name = field ? FIELD_NAMES[field] ?? readable(String(field).replace(/_ids?$/, '')) : '';
        const text = inPlainWords(d.msg);
        if (!name) return readable(text);
        return /^(is|must|contains) /.test(text) ? `${name} ${text}` : `${name}: ${text}`;
      });
    if (messages.length) return `${messages.join('. ')}.`;
  }
  return (detail as { message?: string } | undefined)?.message || fallback;
};

export class ApiError extends Error {}

// While an administrator looks at the site as another role, nothing may be saved
let previewing = false;
export const setPreviewing = (on: boolean) => {
  previewing = on;
};

const inFlight = new Map<string, Promise<unknown>>();

// A double click sends the same write twice; the second call joins the first instead
export function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const method = init?.method ?? 'GET';
  if (method !== 'GET' && previewing) return Promise.reject(new ApiError('Nothing can be changed while you preview a role.'));
  if (method === 'GET' || init?.body instanceof FormData) return request<T>(path, init);
  const key = `${method} ${path} ${init?.body ?? ''}`;
  let pending = inFlight.get(key) as Promise<T> | undefined;
  if (!pending) {
    pending = request<T>(path, init).finally(() => inFlight.delete(key));
    inFlight.set(key, pending);
  }
  return pending;
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  const isFormData = init?.body instanceof FormData;
  const headers: Record<string, string> = isFormData
    ? {}
    : { 'Content-Type': 'application/json' };

  const attempt = () =>
    fetch(`${API_BASE}${path}`, {
      credentials: 'include',
      ...init,
      headers: {
        ...headers,
        ...(init?.headers as Record<string, string> | undefined),
      },
    }).catch(() => {
      throw new ApiError('Cannot reach the server. Check your connection and try again.');
    });

  let res = await attempt();
  if (res.status === 401 && !NO_REFRESH.some((p) => path.startsWith(p)) && (await refreshSession())) {
    res = await attempt();
  }

  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiError(errorDetail(body, `Something went wrong (code ${res.status}). Please try again.`));
  }

  return res;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await send(path, init);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export async function downloadFile(path: string, fileName: string): Promise<void> {
  const url = URL.createObjectURL(await (await send(path)).blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** What the signed-in person may change on the tickets of a project. */
export interface TicketSchema {
  editable_fields: string[];
  capabilities: { can_set_sla: boolean; has_client: boolean; can_ask_client: boolean; can_unassign: boolean };
  comment_visibilities: string[];
  sla_minutes: Record<string, number | null> | null;
  modules: Array<{ id: string; name: string }>;
  categories: Array<{ id: string; name: string }>;
  statuses: WorkflowStatusItem[];
  severities: string[];
  assignable_users: Array<{ id: string; name: string; username?: string | null; email: string; role: string }>;
}
