import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { usePasswordRule } from '../lib/authConfig';
import { useOptions } from '../lib/options';
import { personLabel, RoleRow, TeamRow, UserRow } from '../lib/people';
import { useSubmit } from '../lib/useSubmit';
import { AdvancedOptions, CheckField, Field, FormModal } from './Modal';
import { PermissionPicker, PermissionRow } from './PermissionPicker';

/** Creates a user, or edits the given one. */
export const UserModal: React.FC<{
  user?: UserRow;
  roles: RoleRow[];
  staff: UserRow[];
  onClose: () => void;
  onSaved: (temporaryPassword?: string | null) => Promise<void>;
}> = ({ user, roles, staff, onClose, onSaved }) => {
  const { submit, submitting, error } = useSubmit();
  const { choices } = useOptions();
  const password = usePasswordRule();
  const [form, setForm] = useState({
    name: user?.name ?? '',
    username: user?.username ?? '',
    email: user?.email ?? '',
    password: '',
    role_id: user?.role.id ?? '', // never preselected: the list starts with the most powerful role
    seniority: user?.seniority ?? '',
    reports_to_id: user?.reports_to_id ?? '',
    backup_assignee_id: user?.backup_assignee_id ?? '',
    shift: user?.shift ?? '',
    availability: user?.availability ?? '',
  });
  const bind = (key: keyof typeof form) => ({
    value: form[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [key]: e.target.value }),
  });

  const colleagues = staff.filter((s) => s.id !== user?.id);
  // Roles the server would accept from this administrator, plus the one the user already has
  const assignable = roles.filter((r) => r.id === user?.role.id || (r.can_manage && r.is_active));
  const role = roles.find((r) => r.id === form.role_id);
  const isClient = role?.dashboard_archetype === 'client';

  // Personal permissions: what the role does not include yet, as far as this administrator may hand it out
  const { user: me, hasPermission } = useAuth();
  const canGrant = Boolean(user) && user?.id !== me?.id && Boolean(role) && !isClient && role?.slug !== 'super_admin';
  const [granted, setGranted] = useState(user?.granted_permissions ?? []);
  const permissions = useQuery({
    queryKey: ['rbac-perms'],
    queryFn: () => apiFetch<{ data: PermissionRow[] }>('/rbac/permissions'),
    enabled: canGrant,
  });
  const grantable = (permissions.data?.data ?? []).filter(
    (p) => granted.includes(p.key) || user?.granted_permissions.includes(p.key) || (hasPermission(p.key) && !role?.permissions.includes(p.key))
  );

  const save = () =>
    submit(async () => {
      const shared = {
        name: form.name.trim(),
        username: form.username.trim() || undefined,
        role_id: form.role_id,
        seniority: form.seniority,
        reports_to_id: form.reports_to_id || null,
        backup_assignee_id: isClient ? null : form.backup_assignee_id || null,
        shift: form.shift.trim() || undefined,
        availability: form.availability || undefined,
      };
      const res = user
        ? await apiFetch<{ temporary_password?: string }>(`/rbac/users/${user.id}`, { method: 'PATCH', body: JSON.stringify({ ...shared, granted_permissions: canGrant ? granted : isClient ? [] : undefined }) })
        : await apiFetch<{ temporary_password?: string | null }>('/rbac/users', {
            method: 'POST',
            body: JSON.stringify({ ...shared, email: form.email.trim(), password: form.password || undefined }),
          });
      await onSaved(res.temporary_password);
    });

  return (
    <FormModal title={user ? `Edit ${user.name}` : 'Add User'} submitLabel={user ? 'Save Changes' : 'Create User'} onClose={onClose} onSubmit={save} submitting={submitting} error={error}>
      <Field label="Full name *"><input required minLength={2} maxLength={120} {...bind('name')} /></Field>
      <div className="ops-form-grid">
        <Field label="Username" hint={user ? undefined : 'Generated when left empty'}>
          <input minLength={3} maxLength={64} required={Boolean(user?.username)} autoComplete="off" {...bind('username')} />
        </Field>
        <Field label="Email *" hint={user ? 'Users change their own email in their profile' : undefined}>
          <input type="email" required disabled={Boolean(user)} {...bind('email')} />
        </Field>
      </div>
      {!user && (
        <Field label="Initial password" hint={`Leave empty to generate one. Otherwise ${password.hint}`}>
          <input type="password" autoComplete="new-password" minLength={password.minLength} {...bind('password')} />
        </Field>
      )}
      <div className="ops-form-grid">
        <Field label="Role *">
          <select required {...bind('role_id')}>
            <option value="" disabled>-- Choose a role --</option>
            {assignable.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.is_active ? r.project_access : 'inactive'})</option>)}
          </select>
        </Field>
        <Field label="Seniority *">
          <select required {...bind('seniority')}>
            <option value="" disabled>Select seniority...</option>
            {choices('seniorities').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
        </Field>
      </div>
      <AdvancedOptions title="Optional details" defaultOpen={Boolean(user)}>
      <div className="ops-form-grid">
        <Field label="Reports to">
          <select {...bind('reports_to_id')}>
            <option value="">Nobody (top level)</option>
            <MissingPerson id={form.reports_to_id} people={colleagues} name={user?.reports_to_name} />
            {colleagues.map((m) => <option key={m.id} value={m.id}>{personLabel(m, m.role.name)}</option>)}
          </select>
        </Field>
        {!isClient && (
          <Field label="Backup assignee">
            <select {...bind('backup_assignee_id')}>
              <option value="">None</option>
              <MissingPerson id={form.backup_assignee_id} people={colleagues} />
              {colleagues.map((m) => <option key={m.id} value={m.id}>{personLabel(m, m.role.name)}</option>)}
            </select>
          </Field>
        )}
        {user && !isClient && (
          <>
            <Field label="Shift"><input maxLength={80} {...bind('shift')} /></Field>
            <Field label="Availability">
              <select {...bind('availability')}>
                {choices('availabilities').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
              </select>
            </Field>
          </>
        )}
      </div>
      {canGrant && grantable.length > 0 && (
        <PermissionPicker title="Extra permissions for this person" permissions={grantable} value={granted} onChange={setGranted} />
      )}
      </AdvancedOptions>
    </FormModal>
  );
};

/** Keeps a stored reference selectable when that colleague is no longer active. */
const MissingPerson: React.FC<{ id: string; people: UserRow[]; name?: string | null }> = ({ id, people, name }) =>
  id && !people.some((p) => p.id === id) ? <option value={id}>{name || 'Former colleague'} (inactive)</option> : null;

/** Creates a team, or edits the given one. */
export const TeamModal: React.FC<{ team?: TeamRow; staff: UserRow[]; onClose: () => void; onSaved: () => Promise<void> }> = ({
  team,
  staff,
  onClose,
  onSaved,
}) => {
  const { submit, submitting, error } = useSubmit();
  const { choices } = useOptions();
  const [name, setName] = useState(team?.name ?? '');
  const [teamType, setTeamType] = useState(team?.team_type ?? '');
  const [description, setDescription] = useState(team?.description ?? '');
  const [memberIds, setMemberIds] = useState(team?.members.map((m) => m.user_id) ?? []);
  const [leadId, setLeadId] = useState(team?.lead_user_id ?? '');
  const [search, setSearch] = useState('');

  const people = [
    ...staff.map((u) => ({ id: u.id, label: personLabel(u, u.role.name), search: u.username ?? '' })),
    // Members who have become inactive stay listed, so that they can be removed
    ...(team?.members ?? []).filter((m) => !staff.some((u) => u.id === m.user_id)).map((m) => ({ id: m.user_id, label: `${m.name} (inactive)`, search: '' })),
  ];
  const shown = people.filter((p) => `${p.label} ${p.search}`.toLowerCase().includes(search.trim().toLowerCase()));

  const toggle = (id: string) => {
    setMemberIds((prev) => (prev.includes(id) ? prev.filter((m) => m !== id) : [...prev, id]));
    if (leadId === id) setLeadId('');
  };

  const save = () =>
    submit(async () => {
      const body = JSON.stringify({
        name: name.trim(),
        team_type: teamType,
        description: description.trim() || null,
        member_user_ids: memberIds,
        lead_user_id: leadId || null,
      });
      if (team) await apiFetch(`/rbac/teams/${team.id}`, { method: 'PATCH', body });
      else await apiFetch('/rbac/teams', { method: 'POST', body });
      await onSaved();
    });

  return (
    <FormModal title={team ? `Edit ${team.name}` : 'Create Team'} submitLabel={team ? 'Save Changes' : 'Create Team'} onClose={onClose} onSubmit={save} submitting={submitting} error={error}>
      <Field label="Team name *"><input required minLength={2} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <div className="ops-form-grid">
        <Field label="Type *">
          <select required value={teamType} onChange={(e) => setTeamType(e.target.value)}>
            <option value="" disabled>Select type...</option>
            {choices('team_types').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
        </Field>
        <Field label="Lead">
          <select value={leadId} onChange={(e) => setLeadId(e.target.value)}>
            <option value="">No lead</option>
            {people.filter((p) => memberIds.includes(p.id)).map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </Field>
      </div>
      <Field label="Description"><input value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
      <Field label={`Members (${memberIds.length} selected)`}>
        <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search people" />
      </Field>
      <div style={{ maxHeight: '180px', overflowY: 'auto', padding: '8px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', display: 'flex', flexDirection: 'column', gap: '6px' }}>
        {shown.map((p) => <CheckField key={p.id} label={p.label} checked={memberIds.includes(p.id)} onChange={() => toggle(p.id)} />)}
        {shown.length === 0 && <span style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>Nobody found.</span>}
      </div>
    </FormModal>
  );
};
