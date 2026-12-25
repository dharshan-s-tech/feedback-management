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
  active_tickets: number | null; // null: not allowed to see it
  is_active: boolean;
  pending_approval: boolean;
  two_factor_enabled: boolean | null;
  last_active_at: string | null;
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
  project_access: string; // which projects the role sees, in words
  can_manage: boolean;
}

/** Two people can share a name, so lists always show the email address as well. */
export const personLabel = (person: { name: string; email: string }, role?: string) =>
  `${person.name} (${person.email})${role ? ` · ${role}` : ''}`;
