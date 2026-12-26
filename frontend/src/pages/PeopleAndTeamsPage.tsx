import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { MoreHorizontal, UserPlus, UserRound, Users } from 'lucide-react';
import { apiFetch, ProjectItem } from '../lib/api';
import { RoleRow, TeamRow, UserRow } from '../lib/people';
import { useConfirm } from '../lib/confirm';
import { useOptions } from '../lib/options';
import { PAGE_NAMES } from '../lib/access';
import { refreshTicketData } from '../lib/refresh';
import { usePagedList } from '../lib/usePagedList';
import { useSubmit } from '../lib/useSubmit';
import { useStaggerEntrance } from '../lib/motion';
import { useAuth } from '../context/AuthContext';
import { FormError, TableNote } from '../components/Feedback';
import { ListControls } from '../components/ListControls';
import { MenuItem, Popover } from '../components/Popover';
import { Tabs } from '../components/Tabs';
import { TeamModal, UserModal } from '../components/PeopleModals';

const smallButton = { padding: '3px 9px', fontSize: '11.5px' };

export const PeopleAndTeamsPage: React.FC = () => {
  const { user: me, hasPermission, refreshUser } = useAuth();
  const confirm = useConfirm();
  const queryClient = useQueryClient();
  const { labelOf } = useOptions();
  const { submit, submitting, error } = useSubmit();
  const canManageUsers = hasPermission('user:manage');
  const canManageTeams = hasPermission('team:manage');
  const [tab, setTab] = useState<'users' | 'teams'>(canManageUsers ? 'users' : 'teams');
  // null = closed, 'new' = create, otherwise the entry to edit
  const [userModal, setUserModal] = useState<UserRow | 'new' | null>(null);
  const [teamModal, setTeamModal] = useState<TeamRow | 'new' | null>(null);
  const [flag, setFlag] = useState('');
  const [roleId, setRoleId] = useState('');
  const [msg, setMsg] = useState('');

  const usersQuery = useQuery({
    queryKey: ['rbac-users', 'all'],
    queryFn: () => apiFetch<{ data: UserRow[] }>('/rbac/users?include_inactive=true'),
  });
  const teamsQuery = useQuery({
    queryKey: ['rbac-teams'],
    queryFn: () => apiFetch<{ data: TeamRow[] }>('/rbac/teams'),
  });
  const rolesQuery = useQuery({
    queryKey: ['rbac-roles'],
    queryFn: () => apiFetch<{ data: RoleRow[] }>('/rbac/roles'),
  });

  const projectsQuery = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });

  const projects = projectsQuery.data?.data || [];
  const codeOf = new Map(projects.map((p) => [p.project_flag, p.code]));
  const inProject = (row: { project_flags: number[] }) => !flag || row.project_flags.includes(Number(flag));
  const users = usersQuery.data?.data || [];
  const teams = teamsQuery.data?.data || [];
  const roles = rolesQuery.data?.data || [];
  const pendingUsers = users.filter((u) => u.pending_approval);
  const staff = users.filter((u) => u.is_active && u.role.dashboard_archetype !== 'client');
  const userList = usePagedList(users.filter((u) => inProject(u) && (!roleId || u.role.id === roleId)), (u) => `${u.name} ${u.username ?? ''} ${u.email} ${u.role.name} ${stateOf(u)}`);
  const teamList = usePagedList(teams.filter(inProject), (t) => `${t.name} ${labelOf('team_types', t.team_type)} ${t.members.map((m) => m.name).join(' ')}`);
  const animRef = useStaggerEntrance('.ppl-anim', [tab]);

  // Names and memberships are shown on many pages
  const refresh = () =>
    Promise.all([
      refreshUser(), // the own account can be among the changed ones
      ...['rbac-users', 'rbac-users-profile-lookup', 'rbac-teams', 'projects', 'project-members', 'ticket-schema', 'bs-hub'].map((key) =>
        queryClient.invalidateQueries({ queryKey: [key] })
      ),
    ]);

  const run = (action: () => Promise<string>) => {
    setMsg('');
    return submit(async () => {
      const done = await action();
      await refresh();
      setMsg(done);
    });
  };

  const handleToggleActive = (u: UserRow) =>
    run(async () => {
      await apiFetch(`/rbac/users/${u.id}`, { method: 'PATCH', body: JSON.stringify({ is_active: !u.is_active }) });
      return u.is_active ? `${u.name} was deactivated.` : `${u.name} can sign in now.`;
    });

  const handleResetPassword = async (u: UserRow) => {
    if (!(await confirm({ title: 'Reset password', text: `${u.name} gets a new temporary password and is signed out everywhere.`, confirmLabel: 'Reset password' }))) return;
    return run(async () => {
      const res = await apiFetch<{ temporary_password: string }>(`/rbac/users/${u.id}/reset-password`, { method: 'POST' });
      return `Temporary password for ${u.email} (shown once): ${res.temporary_password}`;
    });
  };

  const handleResetTwoFactor = async (u: UserRow) => {
    if (!(await confirm({ title: 'Reset two-factor sign-in', text: `Two-factor sign-in is turned off for ${u.name}. Only do this after checking who is asking.`, confirmLabel: 'Reset' }))) return;
    return run(async () => {
      await apiFetch(`/rbac/users/${u.id}/reset-2fa`, { method: 'POST' });
      return `Two-factor sign-in was reset for ${u.name}.`;
    });
  };

  const handleDeleteUser = async (u: UserRow) => {
    if (!(await confirm({ title: `Delete ${u.name}`, text: `Their ${u.active_tickets} open ticket(s) become unassigned. This cannot be undone. Deactivating the account can.`, confirmLabel: 'Delete' }))) return;
    return run(async () => {
      await apiFetch(`/rbac/users/${u.id}`, { method: 'DELETE' });
      await refreshTicketData(queryClient);
      return `${u.name} was deleted.`;
    });
  };

  const handleDeleteTeam = async (t: TeamRow) => {
    if (!(await confirm({ title: `Delete ${t.name}`, text: 'Its members lose the project access they had through this team.', confirmLabel: 'Delete' }))) return;
    return run(async () => {
      await apiFetch(`/rbac/teams/${t.id}`, { method: 'DELETE' });
      return `Team ${t.name} was deleted.`;
    });
  };

  return (
    <div ref={animRef} className="page-canvas">
      <div className="ppl-anim" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '18px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '23px', fontWeight: 700 }}>{PAGE_NAMES.people}</h1>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
            Approve new people, choose what they can do and who they report to, and organize teams.
          </p>
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          {projects.length > 0 && (
            <select aria-label="Project flag" value={flag} onChange={(e) => { setFlag(e.target.value); userList.setPage(1); teamList.setPage(1); }} style={{ height: '36px', maxWidth: '230px', padding: '0 10px', fontSize: '12.5px' }}>
              <option value="">All project flags</option>
              {projects.map((p) => <option key={p.id} value={String(p.project_flag)}>Flag {p.project_flag}: {p.name} ({p.code})</option>)}
            </select>
          )}
          <Tabs
            items={[
              { key: 'users', label: `Users (${users.filter(inProject).length})`, icon: UserRound },
              { key: 'teams', label: `Teams (${teams.filter(inProject).length})`, icon: Users },
            ]}
            value={tab}
            onChange={setTab}
          />
          {tab === 'users' && canManageUsers && (
            <button type="button" onClick={() => setUserModal('new')} className="btn-primary"><UserPlus size={14} /> Add User</button>
          )}
          {tab === 'teams' && canManageTeams && (
            <button type="button" onClick={() => setTeamModal('new')} className="btn-primary"><UserPlus size={14} /> New Team</button>
          )}
        </div>
      </div>

      <div style={{ marginBottom: error || rolesQuery.error ? '14px' : 0 }}>
        <FormError message={error || rolesQuery.error?.message} />
      </div>

      {msg && (
        <div role="status" className="ops-card" style={{ marginBottom: '14px', padding: '10px 14px', borderColor: 'var(--resolved-dot)', fontSize: '12.5px', fontWeight: 600 }}>
          ✓ {msg}
        </div>
      )}

      {canManageUsers && pendingUsers.length > 0 && (
        <div className="ops-card ppl-anim" style={{ marginBottom: '16px', borderColor: 'var(--high-dot)' }}>
          <div style={{ fontWeight: 700, fontSize: '13.5px', marginBottom: '8px', color: 'var(--high-text)' }}>
            Pending Registrations ({pendingUsers.length})
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {pendingUsers.map((u) => (
              <div key={u.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', padding: '8px 10px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)' }}>
                <span style={{ fontSize: '13px' }}>
                  <strong>{u.name}</strong> ({u.email}) — requested <strong>{u.role.name}</strong>
                </span>
                {u.can_manage && (
                  <button type="button" disabled={submitting} onClick={() => handleToggleActive(u)} className="btn-primary" style={{ padding: '4px 12px', fontSize: '12px' }}>
                    Approve & Activate
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'users' ? (
        <>
          <ListControls list={userList} placeholder="Search name, username, email, role or status">
            <select aria-label="Role" value={roleId} onChange={(e) => { setRoleId(e.target.value); userList.setPage(1); }} style={{ height: '34px', maxWidth: '230px', padding: '0 10px', fontSize: '12.5px' }}>
              <option value="">All roles</option>
              {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
          </ListControls>
          <div className="ops-card ppl-anim" style={{ padding: 0, overflowX: 'auto' }}>
            <table className="ops-table">
              <thead>
                <tr><th>Name</th><th>Email</th><th>Role</th><th>Project Flags</th><th>Seniority</th><th>Reports To</th><th>Status</th><th>Last Active</th><th>Two-factor</th><th>Active Tickets</th><th></th></tr>
              </thead>
              <tbody>
                <TableNote colSpan={11} query={usersQuery} isEmpty={userList.visible.length === 0} empty="No matching users." />
                {userList.visible.map((u) => (
                  <tr key={u.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{u.name}</div>
                      {u.username && <div className="font-mono" style={{ fontSize: '11.5px', color: 'var(--text-muted)' }}>@{u.username}</div>}
                    </td>
                    <td>{u.email}</td>
                    <td>
                      <span className="badge badge-progress">{u.role.name}</span>
                      {u.granted_permissions.length > 0 && <div style={{ fontSize: '11px', color: 'var(--text-subtle)', marginTop: '3px' }}>+{u.granted_permissions.length} extra permission(s)</div>}
                    </td>
                    <td><ProjectFlags flags={u.project_flags} codeOf={codeOf} /></td>
                    <td>{labelOf('seniorities', u.seniority)}</td>
                    <td>{u.reports_to_name || '—'}</td>
                    <td><span className={`badge ${u.is_active ? 'badge-resolved' : u.pending_approval ? 'badge-high' : 'badge-normal'}`}>{stateOf(u)}</span></td>
                    <td title={u.last_active_at ? new Date(u.last_active_at).toLocaleString() : undefined}>{u.last_active_at ? new Date(u.last_active_at).toLocaleDateString() : canManageUsers ? 'Not yet' : '—'}</td>
                    <td>{u.two_factor_enabled === null ? '—' : u.two_factor_enabled ? 'On' : 'Off'}</td>
                    <td className="font-mono">{u.active_tickets ?? '—'}</td>
                    <td>
                      {canManageUsers && u.can_manage && (
                        <div className="ops-table-actions">
                          <button type="button" onClick={() => setUserModal(u)} className="btn-secondary" style={smallButton}>Edit</button>
                          {u.id !== me?.id && (
                            <Popover label={`More actions for ${u.name}`} align="right" style={smallButton} trigger={<MoreHorizontal size={14} />}>
                              {(close) => (
                                <>
                                  <MenuItem disabled={submitting} onClick={() => { close(); void handleToggleActive(u); }}>{u.is_active ? 'Deactivate' : 'Activate'}</MenuItem>
                                  <MenuItem disabled={submitting} onClick={() => { close(); void handleResetPassword(u); }}>Reset password</MenuItem>
                                  {u.two_factor_enabled && <MenuItem disabled={submitting} onClick={() => { close(); void handleResetTwoFactor(u); }}>Reset two-factor</MenuItem>}
                                  <MenuItem danger disabled={submitting} onClick={() => { close(); void handleDeleteUser(u); }}>Delete</MenuItem>
                                </>
                              )}
                            </Popover>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <>
          <ListControls list={teamList} placeholder="Search team, type or member" />
          <div className="ops-card ppl-anim" style={{ padding: 0, overflowX: 'auto' }}>
            <table className="ops-table">
              <thead><tr><th>Team Name</th><th>Type</th><th>Project Flags</th><th>Lead</th><th>Members</th><th></th></tr></thead>
              <tbody>
                <TableNote colSpan={6} query={teamsQuery} isEmpty={teamList.visible.length === 0} empty={teams.length ? 'No matching teams.' : 'No teams created yet.'} />
                {teamList.visible.map((t) => (
                  <tr key={t.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{t.name}</div>
                      {t.description && <div style={{ fontSize: '11.5px', color: 'var(--text-subtle)' }}>{t.description}</div>}
                    </td>
                    <td><span className="badge badge-normal">{labelOf('team_types', t.team_type)}</span></td>
                    <td><ProjectFlags flags={t.project_flags} codeOf={codeOf} /></td>
                    <td>{t.members.find((m) => m.user_id === t.lead_user_id)?.name || '—'}</td>
                    <td>{t.members.map((m) => m.name).join(', ') || '—'}</td>
                    <td>
                      {canManageTeams && (
                        <div style={{ display: 'flex', gap: '6px' }}>
                          <button type="button" onClick={() => setTeamModal(t)} className="btn-secondary" style={smallButton}>Edit</button>
                          <button type="button" disabled={submitting} onClick={() => handleDeleteTeam(t)} className="btn-secondary" style={smallButton}>Delete</button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {userModal && (
        <UserModal
          user={userModal === 'new' ? undefined : userModal}
          roles={roles}
          staff={staff}
          onClose={() => setUserModal(null)}
          onSaved={async (temporaryPassword) => {
            await refresh();
            setUserModal(null);
            setMsg(temporaryPassword ? `User added. Temporary password (shown once): ${temporaryPassword}` : 'User saved.');
          }}
        />
      )}

      {teamModal && (
        <TeamModal
          team={teamModal === 'new' ? undefined : teamModal}
          staff={staff}
          onClose={() => setTeamModal(null)}
          onSaved={async () => {
            await refresh();
            setTeamModal(null);
            setMsg('Team saved.');
          }}
        />
      )}
    </div>
  );
};

const ProjectFlags: React.FC<{ flags: number[]; codeOf: Map<number | null, string> }> = ({ flags, codeOf }) =>
  flags.length === 0 ? '—' : (
    <div style={{ display: 'flex', gap: '4px', flexWrap: 'wrap' }}>
      {flags.map((f) => <span key={f} className="badge badge-normal font-mono" style={{ fontSize: '10.5px', whiteSpace: 'nowrap' }}>#{f} {codeOf.get(f)}</span>)}
    </div>
  );

const stateOf = (u: UserRow) => (u.is_active ? 'Active' : u.pending_approval ? 'Pending' : 'Deactivated');
