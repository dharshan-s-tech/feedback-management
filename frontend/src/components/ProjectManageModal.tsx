import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { X, Layers, Tag, Users, Mail, Plus, Trash2, Save } from 'lucide-react';
import { apiFetch, ProjectCategoryItem, ProjectItem, ProjectModuleItem } from '../lib/api';
import { useDialog } from '../lib/useDialog';
import { useOptions } from '../lib/options';
import { personLabel, RoleRow, TeamRow, UserRow } from '../lib/people';
import { usePagedList } from '../lib/usePagedList';
import { useSubmit } from '../lib/useSubmit';
import { FormError, TableNote } from './Feedback';
import { ListControls } from './ListControls';
import { CheckField, Field } from './Modal';
import { TaxonomyModal } from './TaxonomyModal';

interface ProjectManageModalProps {
  project: ProjectItem;
  onClose: () => void;
}

interface MemberRow {
  user_id: string;
  name: string;
  email: string;
  global_role: string;
  project_role_name?: string | null;
}

interface RouteRow {
  id: string;
  module_id: string | null;
  module_name: string;
  leader_name: string;
  to_emails: string[];
  cc_emails: string[];
  notify_on_new_feedback: boolean;
  notify_on_status_change: boolean;
  notify_on_assignment: boolean;
}

const card = { padding: '14px', display: 'flex', flexDirection: 'column', gap: '10px' } as const;
const row = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', padding: '7px 10px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', fontSize: '12.5px' } as const;
const smallButton = { padding: '2px 8px', fontSize: '11px' };
const splitEmails = (value: string) => value.split(',').map((s) => s.trim()).filter(Boolean);

const EMPTY_ROUTE = { module_id: '', leader_name: '', to: '', cc: '', notify_on_new_feedback: true, notify_on_status_change: true, notify_on_assignment: true };

export const ProjectManageModal: React.FC<ProjectManageModalProps> = ({ project, onClose }) => {
  const modalRef = useDialog(onClose);
  const queryClient = useQueryClient();
  const { labelOf } = useOptions();
  const [tab, setTab] = useState<'taxonomies' | 'people' | 'email'>('taxonomies');
  const [msg, setMsg] = useState('');
  const { submit, submitting, error, setError } = useSubmit();

  const modsQuery = useQuery({
    queryKey: ['modules', project.id, 'all'],
    queryFn: () => apiFetch<{ data: ProjectModuleItem[] }>(`/projects/${project.id}/modules?include_archived=true`),
  });
  const catsQuery = useQuery({
    queryKey: ['categories', project.id, 'all'],
    queryFn: () => apiFetch<{ data: ProjectCategoryItem[] }>(`/projects/${project.id}/categories?include_archived=true`),
  });
  const membersQuery = useQuery({
    queryKey: ['project-members', project.id],
    queryFn: () =>
      apiFetch<{ direct_members: MemberRow[]; team_members: Array<MemberRow & { team_id: string; team_name: string }> }>(`/projects/${project.id}/members`),
    enabled: tab === 'people',
  });
  const usersQuery = useQuery({
    queryKey: ['rbac-users', 'active'],
    queryFn: () => apiFetch<{ data: UserRow[] }>('/rbac/users'),
    enabled: tab === 'people',
  });
  const teamsQuery = useQuery({
    queryKey: ['rbac-teams'],
    queryFn: () => apiFetch<{ data: TeamRow[] }>('/rbac/teams'),
    enabled: tab === 'people',
  });
  const rolesQuery = useQuery({
    queryKey: ['rbac-roles'],
    queryFn: () => apiFetch<{ data: RoleRow[] }>('/rbac/roles'),
    enabled: tab === 'people',
  });
  const routesQuery = useQuery({
    queryKey: ['email-routes', project.id],
    queryFn: () => apiFetch<{ data: RouteRow[] }>(`/projects/${project.id}/email-routes`),
    enabled: tab === 'email',
  });

  const [editing, setEditing] = useState<React.ComponentProps<typeof TaxonomyModal>['target'] | null>(null);
  const [assignUserId, setAssignUserId] = useState('');
  const [assignRoleOverrideId, setAssignRoleOverrideId] = useState('');
  const [assignTeamId, setAssignTeamId] = useState('');
  const [route, setRoute] = useState(EMPTY_ROUTE);

  const modules = modsQuery.data?.data || [];
  const members = membersQuery.data?.direct_members || [];
  const teamMembers = membersQuery.data?.team_members || [];
  const moduleList = usePagedList(modules, (m) => `${m.name} ${m.status}`);
  const categoryList = usePagedList(catsQuery.data?.data || [], (c) => `${c.name} ${c.default_severity} ${c.status}`);
  const memberList = usePagedList(members, (m) => `${m.name} ${m.email} ${m.project_role_name || m.global_role}`);

  const flash = (text: string) => {
    setMsg(text);
    setTimeout(() => setMsg(''), 2500);
  };

  const refresh = (...keys: string[]) => Promise.all(keys.map((key) => queryClient.invalidateQueries({ queryKey: [key] })));
  const refreshTaxonomy = () => refresh('modules', 'categories', 'ticket-schema');
  // Who can be assigned and what people see depends on the members
  const refreshMembers = () => refresh('project-members', 'projects', 'ticket-schema', 'bs-hub');

  const loadError = [modsQuery, catsQuery, membersQuery, usersQuery, teamsQuery, rolesQuery].find((q) => q.error)?.error;

  const switchTab = (next: typeof tab) => {
    setTab(next);
    setError('');
  };

  const toggleArchived = (kind: 'modules' | 'categories', item: { id: string; status: string }) =>
    submit(async () => {
      await apiFetch(`/projects/${project.id}/${kind}/${item.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: item.status === 'active' ? 'archived' : 'active' }),
      });
      await refreshTaxonomy();
    });

  const handleAssignUser = (e: React.FormEvent) => {
    e.preventDefault();
    return submit(async () => {
      await apiFetch(`/projects/${project.id}/members`, {
        method: 'POST',
        body: JSON.stringify({ user_id: assignUserId, project_role_id: assignRoleOverrideId || null }),
      });
      setAssignUserId('');
      setAssignRoleOverrideId('');
      await refreshMembers();
      flash('User assigned');
    });
  };

  const handleAssignTeam = (e: React.FormEvent) => {
    e.preventDefault();
    return submit(async () => {
      await apiFetch(`/projects/${project.id}/teams`, { method: 'POST', body: JSON.stringify({ team_id: assignTeamId }) });
      setAssignTeamId('');
      await refreshMembers();
      flash('Team attached');
    });
  };

  const handleRemove = (path: string) =>
    submit(async () => {
      await apiFetch(`/projects/${project.id}/${path}`, { method: 'DELETE' });
      await refreshMembers();
    });

  const handleSaveRoute = (e: React.FormEvent) => {
    e.preventDefault();
    return submit(async () => {
      const { module_id, leader_name, to, cc, ...notify } = route;
      await apiFetch(`/projects/${project.id}/email-routes`, {
        method: 'PUT',
        body: JSON.stringify({ module_id: module_id || null, leader_name: leader_name.trim(), to_emails: splitEmails(to), cc_emails: splitEmails(cc), ...notify }),
      });
      setRoute(EMPTY_ROUTE);
      await routesQuery.refetch();
      flash('Email alert rule saved');
    });
  };

  // Loads the rule that already exists for the module, so saving does not silently replace it
  const pickRoute = (moduleId: string) => {
    const existing = routesQuery.data?.data.find((r) => (r.module_id ?? '') === moduleId);
    setRoute(
      existing
        ? { ...existing, module_id: moduleId, to: existing.to_emails.join(', '), cc: existing.cc_emails.join(', ') }
        : { ...EMPTY_ROUTE, module_id: moduleId }
    );
  };

  const eligibleUsers = (usersQuery.data?.data || []).filter(
    (u) => !(project.space_type === 'internal' && u.role.dashboard_archetype === 'client')
  );
  const chosenUser = eligibleUsers.find((u) => u.id === assignUserId);
  // Clients can only get client roles here, and staff only staff roles
  const overrideRoles = (rolesQuery.data?.data || []).filter(
    (r) => chosenUser && r.is_active && r.can_manage && (r.dashboard_archetype === 'client') === (chosenUser.role.dashboard_archetype === 'client')
  );
  const freeTeams = (teamsQuery.data?.data || []).filter((t) => !project.teams.some((attached) => attached.id === t.id));

  const taxonomyActions = (kind: 'modules' | 'categories', item: ProjectModuleItem | ProjectCategoryItem) => (
    <span style={{ display: 'flex', gap: '6px' }}>
      <button type="button" className="btn-secondary" style={smallButton} onClick={() => setEditing({ kind, item } as typeof editing)}>Edit</button>
      <button type="button" disabled={submitting} className="btn-secondary" style={smallButton} onClick={() => toggleArchived(kind, item)}>
        {item.status === 'active' ? 'Archive' : 'Restore'}
      </button>
    </span>
  );

  return (
    <>
      <div className="modal-overlay" onClick={onClose}>
        <div ref={modalRef} role="dialog" tabIndex={-1} aria-modal="true" aria-label={`${project.name} setup`} className="modal-content" onClick={(e) => e.stopPropagation()} style={{ maxWidth: '920px', maxHeight: '90vh' }}>
          {/* Header */}
          <div style={{ padding: '18px 24px', borderBottom: '1px solid var(--border-subtle)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                <span className="font-mono" style={{ fontSize: '12px', fontWeight: 700, color: 'var(--primary)' }}>{project.code}</span>
                <span className={`badge ${project.space_type === 'external' ? 'badge-progress' : 'badge-medium'}`}>{project.space_type.toUpperCase()}</span>
              </div>
              <h2 style={{ fontSize: '18px', fontWeight: 700 }}>{project.name} — Project Setup</h2>
            </div>
            <button aria-label="Close" type="button" onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
              <X size={18} />
            </button>
          </div>

          {/* Sub-tabs */}
          <div style={{ padding: '12px 24px', borderBottom: '1px solid var(--border-subtle)', display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            <button type="button" onClick={() => switchTab('taxonomies')} className={tab === 'taxonomies' ? 'btn-primary' : 'btn-secondary'}>
              <Layers size={14} /> Modules & Categories
            </button>
            <button type="button" onClick={() => switchTab('people')} className={tab === 'people' ? 'btn-primary' : 'btn-secondary'}>
              <Users size={14} /> People & Teams
            </button>
            <button type="button" onClick={() => switchTab('email')} className={tab === 'email' ? 'btn-primary' : 'btn-secondary'}>
              <Mail size={14} /> Email Alerts
            </button>
            {msg && <span role="status" style={{ marginLeft: 'auto', fontSize: '12px', fontWeight: 600, color: 'var(--resolved-text)' }}>✓ {msg}</span>}
          </div>

          {/* Body */}
          <div style={{ padding: '20px 24px', overflowY: 'auto', flex: 1, display: 'flex', flexDirection: 'column', gap: '18px' }}>
            <FormError message={error || loadError?.message} />
            {tab === 'taxonomies' && (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '18px' }}>
                <div className="ops-card" style={card}>
                  <div style={{ fontWeight: 700, fontSize: '13.5px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <Layers size={14} color="var(--primary)" /> Modules
                  </div>
                  <ListControls list={moduleList} placeholder="Search modules">
                    <button type="button" className="btn-primary" onClick={() => setEditing({ kind: 'modules' })}><Plus size={14} /> Add</button>
                  </ListControls>
                  {moduleList.visible.map((m) => (
                    <div key={m.id} style={row}>
                      <span style={{ opacity: m.status === 'archived' ? 0.5 : 1 }}>
                        <strong>{m.name}</strong>
                        <span className="badge badge-medium" style={{ marginLeft: '6px', fontSize: '10px' }}>{labelOf('taxonomy_visibilities', m.visibility)}</span>
                      </span>
                      {taxonomyActions('modules', m)}
                    </div>
                  ))}
                </div>

                <div className="ops-card" style={card}>
                  <div style={{ fontWeight: 700, fontSize: '13.5px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <Tag size={14} color="var(--primary)" /> Categories
                  </div>
                  <ListControls list={categoryList} placeholder="Search categories">
                    <button type="button" className="btn-primary" onClick={() => setEditing({ kind: 'categories' })}><Plus size={14} /> Add</button>
                  </ListControls>
                  {categoryList.visible.map((c) => (
                    <div key={c.id} style={row}>
                      <span style={{ opacity: c.status === 'archived' ? 0.5 : 1 }}>
                        <strong>{c.name}</strong>
                        <span className={`badge badge-${c.default_severity}`} style={{ marginLeft: '6px', fontSize: '10px' }}>{labelOf('severities', c.default_severity)}</span>
                        {c.visibility === 'internal_only' && (
                          <span className="badge badge-medium" style={{ marginLeft: '6px', fontSize: '10px' }}>{labelOf('taxonomy_visibilities', c.visibility)}</span>
                        )}
                      </span>
                      {taxonomyActions('categories', c)}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {tab === 'people' && (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '18px' }}>
                <div className="ops-card" style={card}>
                  <div style={{ fontWeight: 700, fontSize: '13.5px' }}>People assigned directly</div>
                  <form onSubmit={handleAssignUser} style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                    <Field label="Person *">
                      <select required value={assignUserId} onChange={(e) => { setAssignUserId(e.target.value); setAssignRoleOverrideId(''); }}>
                        <option value="">Select user...</option>
                        {eligibleUsers.map((u) => <option key={u.id} value={u.id}>{personLabel(u, u.role.name)}</option>)}
                      </select>
                    </Field>
                    <Field label="Role in this project">
                      <select value={assignRoleOverrideId} disabled={!chosenUser} onChange={(e) => setAssignRoleOverrideId(e.target.value)}>
                        <option value="">Same as the global role</option>
                        {overrideRoles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                      </select>
                    </Field>
                    <button type="submit" disabled={submitting} className="btn-primary" style={{ alignSelf: 'flex-end' }}>Assign</button>
                  </form>
                  <ListControls list={memberList} placeholder="Search members" />
                  {memberList.visible.map((m) => (
                    <div key={m.user_id} style={row}>
                      <div>
                        <strong>{m.name}</strong> <span style={{ color: 'var(--text-subtle)' }}>{m.project_role_name || m.global_role}</span>
                        <div style={{ color: 'var(--text-subtle)', fontSize: '11.5px' }}>{m.email}</div>
                      </div>
                      <button type="button" disabled={submitting} onClick={() => handleRemove(`members/${m.user_id}`)} className="btn-secondary" aria-label={`Remove ${m.name}`} style={{ padding: '3px 7px' }}>
                        <Trash2 size={12} />
                      </button>
                    </div>
                  ))}
                </div>

                <div className="ops-card" style={card}>
                  <div style={{ fontWeight: 700, fontSize: '13.5px' }}>Attached teams</div>
                  <form onSubmit={handleAssignTeam} style={{ display: 'flex', gap: '8px', alignItems: 'end' }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <Field label="Team *">
                        <select required value={assignTeamId} onChange={(e) => setAssignTeamId(e.target.value)}>
                          <option value="">Select team...</option>
                          {freeTeams.map((t) => <option key={t.id} value={t.id}>{t.name} ({labelOf('team_types', t.team_type)})</option>)}
                        </select>
                      </Field>
                    </div>
                    <button type="submit" disabled={submitting} className="btn-primary">Attach</button>
                  </form>
                  {project.teams.map((t) => (
                    <div key={t.id} style={row}>
                      <div>
                        <strong>{t.name}</strong>
                        <span className="badge badge-medium" style={{ marginLeft: '6px', fontSize: '10px' }}>{labelOf('team_types', t.team_type)}</span>
                        <div style={{ color: 'var(--text-subtle)', fontSize: '11.5px' }}>
                          {teamMembers.filter((m) => m.team_id === t.id).map((m) => m.name).join(', ') || 'No members'}
                        </div>
                      </div>
                      <button type="button" disabled={submitting} onClick={() => handleRemove(`teams/${t.id}`)} className="btn-secondary" aria-label={`Remove ${t.name}`} style={{ padding: '3px 7px' }}>
                        <Trash2 size={12} />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {tab === 'email' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                <form onSubmit={handleSaveRoute} className="ops-card" style={card}>
                  <div style={{ fontWeight: 700, fontSize: '13.5px' }}>Who is emailed about tickets</div>
                  <div className="ops-form-grid">
                    <Field label="Module">
                      <select value={route.module_id} onChange={(e) => pickRoute(e.target.value)}>
                        <option value="">Project default (all modules)</option>
                        {modules
                          .filter((m) => m.status === 'active' || m.id === route.module_id)
                          .map((m) => <option key={m.id} value={m.id}>{m.name}{m.status === 'active' ? '' : ' (archived)'}</option>)}
                      </select>
                    </Field>
                    <Field label="Owner / leader *">
                      <input required maxLength={120} value={route.leader_name} onChange={(e) => setRoute({ ...route, leader_name: e.target.value })} />
                    </Field>
                    <Field label="To" hint="Separate addresses with commas"><input value={route.to} onChange={(e) => setRoute({ ...route, to: e.target.value })} /></Field>
                    <Field label="CC" hint="Separate addresses with commas"><input value={route.cc} onChange={(e) => setRoute({ ...route, cc: e.target.value })} /></Field>
                  </div>
                  <div style={{ display: 'flex', gap: '16px', flexWrap: 'wrap', alignItems: 'center' }}>
                    <CheckField label="New tickets" checked={route.notify_on_new_feedback} onChange={(v) => setRoute({ ...route, notify_on_new_feedback: v })} />
                    <CheckField label="Status changes" checked={route.notify_on_status_change} onChange={(v) => setRoute({ ...route, notify_on_status_change: v })} />
                    <CheckField label="Assignments" checked={route.notify_on_assignment} onChange={(v) => setRoute({ ...route, notify_on_assignment: v })} />
                    <button type="submit" disabled={submitting || !routesQuery.data} className="btn-primary" style={{ marginLeft: 'auto' }}><Save size={13} /> Save Rule</button>
                  </div>
                </form>

                <div className="ops-card" style={{ padding: 0 }}>
                  <table className="ops-table">
                    <thead><tr><th>Module</th><th>Leader</th><th>To</th><th>CC</th><th></th></tr></thead>
                    <tbody>
                      <TableNote colSpan={5} query={routesQuery} isEmpty={!routesQuery.data?.data.length} empty="No email rules yet." />
                      {(routesQuery.data?.data || []).map((r) => (
                        <tr key={r.id}>
                          <td style={{ fontWeight: 600 }}>{r.module_name}</td>
                          <td>{r.leader_name}</td>
                          <td style={{ fontSize: '12px' }}>{r.to_emails.join(', ') || '—'}</td>
                          <td style={{ fontSize: '12px' }}>{r.cc_emails.join(', ') || '—'}</td>
                          <td><button type="button" className="btn-secondary" style={smallButton} onClick={() => pickRoute(r.module_id ?? '')}>Edit</button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
      {editing && (
        <TaxonomyModal
          projectId={project.id}
          target={editing}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            await refreshTaxonomy();
            setEditing(null);
          }}
        />
      )}
    </>
  );
};
