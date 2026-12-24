export interface UserRow {
  id: string;
  name: string;
  username?: string | null;
  email: string;
  seniority: string;
  shift: string;
  availability: string;
  reports_to_id: string | null;
  reports_to_name?: string | null;
  backup_assignee_id: string | null;
  active_tickets: number;
  is_active: boolean;
  pending_approval: boolean;
  two_factor_enabled: boolean;
  can_manage: boolean;
  granted_permissions: string[];
  project_flags: number[];
  role: { id: string; name: string; dashboard_archetype: string };
}

export interface TeamRow {
  id: string;
  name: string;
  team_type: string;
  description: string | null;
  lead_user_id: string | null;
  project_flags: number[];
  members: Array<{ user_id: string; name: string; team_role: string }>;
}

export interface RoleRow {
  id: string;
  slug: string;
  name: string;
  description: string | null;
  dashboard_archetype: string;
  ticket_form_mode: string;
  hierarchy_rank: number;
  is_system_default: boolean;
  is_active: boolean;
  permissions: string[];
  can_manage: boolean;
}

/** Two people can share a name, so lists always show something unique as well. */
export const personLabel = (person: { name: string; username?: string | null; email: string }, role?: string) =>
  `${person.name} · ${person.username ? `@${person.username}` : person.email}${role ? ` (${role})` : ''}`;
