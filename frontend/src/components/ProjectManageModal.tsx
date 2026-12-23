import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { X, Layers, Tag, Users, Mail, Plus, Trash2, Save } from 'lucide-react';
import {
  apiFetch,
  ProjectCategoryItem,
  ProjectItem,
  ProjectModuleItem,
  Severity,
} from '../lib/api';
import { useModalEntrance } from '../lib/motion';
import { useSubmit } from '../lib/useSubmit';
import { FormError } from './Feedback';

interface ProjectManageModalProps {
  project: ProjectItem;
  onClose: () => void;
}

export const ProjectManageModal: React.FC<ProjectManageModalProps> = ({ project, onClose }) => {
  const modalRef = useModalEntrance();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<'taxonomies' | 'people' | 'email'>('taxonomies');
  const [msg, setMsg] = useState('');
  const { submit, submitting, error, setError } = useSubmit();

  const { data: modsRes, error: modsError } = useQuery({
    queryKey: ['modules', project.id, 'all'],
    queryFn: () => apiFetch<{ data: ProjectModuleItem[] }>(`/projects/${project.id}/modules?include_archived=true`),
  });

  const { data: catsRes, error: catsError } = useQuery({
    queryKey: ['categories', project.id, 'all'],
    queryFn: () => apiFetch<{ data: ProjectCategoryItem[] }>(`/projects/${project.id}/categories?include_archived=true`),
  });

  const { data: membersRes, refetch: refetchMembers, error: membersError } = useQuery({
    queryKey: ['project-members', project.id],
    queryFn: () =>
      apiFetch<{
        direct_members: Array<{
          user_id: string;
          name: string;
          email: string;
          global_role: string;
          project_role_name?: string | null;
        }>;
        team_members: Array<{ team_id: string; team_name: string; user_id: string; name: string }>;
      }>(`/projects/${project.id}/members`),
    enabled: tab === 'people',
  });

  const { data: usersRes, error: usersError } = useQuery({
    queryKey: ['rbac-users', 'active'],
    queryFn: () =>
      apiFetch<{
        data: Array<{ id: string; name: string; seniority: string; role: { id: string; name: string; dashboard_archetype: string } }>;
      }>('/rbac/users'),
    enabled: tab === 'people',
  });

  const { data: teamsRes, error: teamsError } = useQuery({
    queryKey: ['rbac-teams'],
    queryFn: () => apiFetch<{ data: Array<{ id: string; name: string; team_type: string }> }>('/rbac/teams'),
    enabled: tab === 'people',
  });

  const { data: rolesRes, error: rolesError } = useQuery({
    queryKey: ['rbac-roles'],
    queryFn: () => apiFetch<{ data: Array<{ id: string; name: string }> }>('/rbac/roles'),
    enabled: tab === 'people',
  });

  const { data: routesRes, refetch: refetchRoutes, error: routesError } = useQuery({
    queryKey: ['email-routes', project.id],
    queryFn: () =>
      apiFetch<{
        data: Array<{
          id: string;
          module_name: string;
          leader_name: string;
          to_emails: string[];
          cc_emails: string[];
        }>;
      }>(`/projects/${project.id}/email-routes`),
    enabled: tab === 'email',
  });

  // Taxonomies form state
  const [modName, setModName] = useState('');
  const [modVis, setModVis] = useState<'all' | 'internal_only'>('all');
  const [catName, setCatName] = useState('');
  const [catSev, setCatSev] = useState<Severity>('medium');

  // People assignment state
  const [assignUserId, setAssignUserId] = useState('');
  const [assignRoleOverrideId, setAssignRoleOverrideId] = useState('');
  const [assignTeamId, setAssignTeamId] = useState('');

  // Email route state
  const [routeModId, setRouteModId] = useState('');
  const [routeLeader, setRouteLeader] = useState('');
  const [routeTo, setRouteTo] = useState('');
  const [routeCc, setRouteCc] = useState('');

  const flash = (text: string) => {
    setMsg(text);
    setTimeout(() => setMsg(''), 2500);
  };

  const refreshTaxonomy = () =>
    Promise.all(
      [['modules', project.id], ['categories', project.id], ['ticket-schema']].map((queryKey) =>
        queryClient.invalidateQueries({ queryKey })
      )
    );

  const loadError = modsError || catsError || membersError || usersError || teamsError || rolesError || routesError;

  const switchTab = (next: typeof tab) => {
    setTab(next);
    setError('');
  };

  const handleAddModule = (e: React.FormEvent) => {
    e.preventDefault();
    if (!modName.trim()) return;
    return submit(async () => {
      await apiFetch(`/projects/${project.id}/modules`, {
        method: 'POST',
        body: JSON.stringify({ name: modName, visibility: modVis }),
      });
      setModName('');
      await refreshTaxonomy();
      flash('Module added');
    });
  };

  const handleToggleModule = (m: ProjectModuleItem) =>
    submit(async () => {
      await apiFetch(`/projects/${project.id}/modules/${m.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: m.status === 'active' ? 'archived' : 'active' }),
      });
      await refreshTaxonomy();
    });

  const handleAddCategory = (e: React.FormEvent) => {
    e.preventDefault();
    if (!catName.trim()) return;
    return submit(async () => {
      await apiFetch(`/projects/${project.id}/categories`, {
        method: 'POST',
        body: JSON.stringify({ name: catName, visibility: 'all', default_severity: catSev }),
      });
      setCatName('');
      await refreshTaxonomy();
      flash('Category added');
    });
  };

  const handleToggleCategory = (c: ProjectCategoryItem) =>
    submit(async () => {
      await apiFetch(`/projects/${project.id}/categories/${c.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: c.status === 'active' ? 'archived' : 'active' }),
      });
      await refreshTaxonomy();
    });

  const handleAssignUser = (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignUserId) return;
    return submit(async () => {
      await apiFetch(`/projects/${project.id}/members`, {
        method: 'POST',
        body: JSON.stringify({ user_id: assignUserId, project_role_id: assignRoleOverrideId || null }),
      });
      setAssignUserId('');
      await refetchMembers();
      flash('User assigned');
    });
  };

  const handleRemoveUser = (userId: string) =>
    submit(async () => {
      await apiFetch(`/projects/${project.id}/members/${userId}`, { method: 'DELETE' });
      await refetchMembers();
    });

  const handleAssignTeam = (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignTeamId) return;
    return submit(async () => {
      await apiFetch(`/projects/${project.id}/teams`, {
        method: 'POST',
        body: JSON.stringify({ team_id: assignTeamId }),
      });
      setAssignTeamId('');
      await refetchMembers();
      await queryClient.invalidateQueries({ queryKey: ['projects'] });
      flash('Team attached');
    });
  };

  const handleRemoveTeam = (teamId: string) =>
    submit(async () => {
      await apiFetch(`/projects/${project.id}/teams/${teamId}`, { method: 'DELETE' });
      await refetchMembers();
      await queryClient.invalidateQueries({ queryKey: ['projects'] });
    });

  const handleSaveRoute = (e: React.FormEvent) => {
    e.preventDefault();
    if (!routeLeader.trim()) return;
    return submit(async () => {
      await apiFetch(`/projects/${project.id}/email-routes`, {
        method: 'PUT',
        body: JSON.stringify({
          module_id: routeModId || null,
          leader_name: routeLeader,
          to_emails: routeTo.split(',').map((s) => s.trim()).filter(Boolean),
          cc_emails: routeCc.split(',').map((s) => s.trim()).filter(Boolean),
          notify_on_new_feedback: true,
          notify_on_status_change: true,
        }),
      });
      setRouteLeader('');
      setRouteTo('');
      setRouteCc('');
      await refetchRoutes();
      flash('Email alert rule saved');
    });
  };

  const eligibleUsers = (usersRes?.data || []).filter(
    (u) => !(project.space_type === 'internal' && u.role.dashboard_archetype === 'client')
  );

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div
        ref={modalRef}
        className="modal-content"
        onClick={(e) => e.stopPropagation()}
        style={{ maxWidth: '860px', maxHeight: '90vh' }}
      >
        {/* Header */}
        <div style={{ padding: '18px 24px', borderBottom: '1px solid var(--border-subtle)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
              <span className="font-mono" style={{ fontSize: '12px', fontWeight: 700, color: 'var(--primary)' }}>{project.code}</span>
              <span className={`badge ${project.space_type === 'external' ? 'badge-progress' : 'badge-medium'}`}>
                {project.space_type.toUpperCase()}
              </span>
            </div>
            <h2 style={{ fontSize: '18px', fontWeight: 700 }}>{project.name} — Project Setup</h2>
          </div>
          <button aria-label="Close" type="button" onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={18} />
          </button>
        </div>

        {/* Sub-tabs */}
        <div style={{ padding: '12px 24px', borderBottom: '1px solid var(--border-subtle)', display: 'flex', gap: '8px', alignItems: 'center' }}>
          <button type="button" onClick={() => switchTab('taxonomies')} className={tab === 'taxonomies' ? 'btn-primary' : 'btn-secondary'}>
            <Layers size={14} /> Modules & Categories
          </button>
          <button type="button" onClick={() => switchTab('people')} className={tab === 'people' ? 'btn-primary' : 'btn-secondary'}>
            <Users size={14} /> People & Teams
          </button>
          <button type="button" onClick={() => switchTab('email')} className={tab === 'email' ? 'btn-primary' : 'btn-secondary'}>
            <Mail size={14} /> Email Alerts
          </button>
          {msg && <span style={{ marginLeft: 'auto', fontSize: '12px', fontWeight: 600, color: 'var(--resolved-text)' }}>✓ {msg}</span>}
        </div>

        {/* Body */}
        <div style={{ padding: '20px 24px', overflowY: 'auto', flex: 1, display: 'flex', flexDirection: 'column', gap: '18px' }}>
          <FormError message={error || loadError?.message} />
          {tab === 'taxonomies' && (
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '18px' }}>
              {/* Modules */}
              <div className="ops-card" style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <div style={{ fontWeight: 700, fontSize: '13.5px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <Layers size={14} color="var(--primary)" /> Exclusive Modules
                </div>
                <form onSubmit={handleAddModule} style={{ display: 'flex', gap: '6px' }}>
                  <input type="text" required value={modName} onChange={(e) => setModName(e.target.value)} placeholder="New module..." style={{ flex: 1, height: '32px', padding: '0 8px', fontSize: '12.5px' }} />
                  <select value={modVis} onChange={(e) => setModVis(e.target.value as any)} style={{ height: '32px', padding: '0 6px', fontSize: '12px' }}>
                    <option value="all">Public</option>
                    <option value="internal_only">Internal</option>
                  </select>
                  <button type="submit" disabled={submitting} className="btn-primary" style={{ padding: '0 10px', height: '32px' }} aria-label="Add"><Plus size={14} /></button>
                </form>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  {(modsRes?.data || []).map((m) => (
                    <div key={m.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '7px 10px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', fontSize: '12.5px' }}>
                      <div>
                        <span style={{ fontWeight: 600, opacity: m.status === 'archived' ? 0.5 : 1 }}>{m.name}</span>
                        <span className="badge badge-medium" style={{ marginLeft: '6px', fontSize: '10px' }}>{m.visibility === 'all' ? 'Client + Dev' : 'Internal'}</span>
                      </div>
                      <button type="button" disabled={submitting} onClick={() => handleToggleModule(m)} className="btn-secondary" style={{ padding: '2px 8px', fontSize: '11px' }}>
                        {m.status === 'active' ? 'Archive' : 'Restore'}
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              {/* Categories */}
              <div className="ops-card" style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <div style={{ fontWeight: 700, fontSize: '13.5px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <Tag size={14} color="var(--primary)" /> Exclusive Categories
                </div>
                <form onSubmit={handleAddCategory} style={{ display: 'flex', gap: '6px' }}>
                  <input type="text" required value={catName} onChange={(e) => setCatName(e.target.value)} placeholder="New category..." style={{ flex: 1, height: '32px', padding: '0 8px', fontSize: '12.5px' }} />
                  <select value={catSev} onChange={(e) => setCatSev(e.target.value as Severity)} style={{ height: '32px', padding: '0 6px', fontSize: '12px' }}>
                    <option value="critical">Critical</option>
                    <option value="high">High</option>
                    <option value="medium">Medium</option>
                    <option value="low">Low</option>
                  </select>
                  <button type="submit" disabled={submitting} className="btn-primary" style={{ padding: '0 10px', height: '32px' }} aria-label="Add"><Plus size={14} /></button>
                </form>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  {(catsRes?.data || []).map((c) => (
                    <div key={c.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '7px 10px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', fontSize: '12.5px' }}>
                      <span style={{ fontWeight: 600, opacity: c.status === 'archived' ? 0.5 : 1 }}>{c.name}</span>
                      <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <span className={`badge badge-${c.default_severity}`} style={{ fontSize: '10px' }}>{c.default_severity}</span>
                        <button type="button" disabled={submitting} onClick={() => handleToggleCategory(c)} className="btn-secondary" style={{ padding: '2px 8px', fontSize: '11px' }}>
                          {c.status === 'active' ? 'Archive' : 'Restore'}
                        </button>
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {tab === 'people' && (
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '18px' }}>
              {/* Direct Users */}
              <div className="ops-card" style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <div style={{ fontWeight: 700, fontSize: '13.5px' }}>Assign Individual User (Clients / Leads / Juniors)</div>
                <form onSubmit={handleAssignUser} style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  <select required value={assignUserId} onChange={(e) => setAssignUserId(e.target.value)} style={{ height: '32px', padding: '0 8px', fontSize: '12.5px' }}>
                    <option value="">Select user...</option>
                    {eligibleUsers.map((u) => <option key={u.id} value={u.id}>{u.name} ({u.role.name})</option>)}
                  </select>
                  <div style={{ display: 'flex', gap: '6px' }}>
                    <select value={assignRoleOverrideId} onChange={(e) => setAssignRoleOverrideId(e.target.value)} style={{ flex: 1, height: '32px', padding: '0 8px', fontSize: '12px' }}>
                      <option value="">Use Global Role</option>
                      {(rolesRes?.data || []).map((r) => <option key={r.id} value={r.id}>Override: {r.name}</option>)}
                    </select>
                    <button type="submit" disabled={submitting} className="btn-primary" style={{ height: '32px' }}>Assign</button>
                  </div>
                </form>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', marginTop: '4px' }}>
                  {(membersRes?.direct_members || []).map((m) => (
                    <div key={m.user_id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '7px 10px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', fontSize: '12.5px' }}>
                      <div>
                        <strong>{m.name}</strong>
                        <span style={{ color: 'var(--text-subtle)', marginLeft: '6px', fontSize: '11.5px' }}>
                          {m.project_role_name || m.global_role}
                        </span>
                      </div>
                      <button type="button" disabled={submitting} onClick={() => handleRemoveUser(m.user_id)} className="btn-secondary" aria-label="Remove" style={{ padding: '3px 7px' }}>
                        <Trash2 size={12} />
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              {/* Teams */}
              <div className="ops-card" style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <div style={{ fontWeight: 700, fontSize: '13.5px' }}>Attach Dev / Support Teams</div>
                <form onSubmit={handleAssignTeam} style={{ display: 'flex', gap: '6px' }}>
                  <select required value={assignTeamId} onChange={(e) => setAssignTeamId(e.target.value)} style={{ flex: 1, height: '32px', padding: '0 8px', fontSize: '12.5px' }}>
                    <option value="">Select team...</option>
                    {(teamsRes?.data || []).map((t) => <option key={t.id} value={t.id}>{t.name} ({t.team_type})</option>)}
                  </select>
                  <button type="submit" disabled={submitting} className="btn-primary" style={{ height: '32px' }}>Attach</button>
                </form>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', marginTop: '4px' }}>
                  {project.teams.map((t) => (
                    <div key={t.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '7px 10px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', fontSize: '12.5px' }}>
                      <div>
                        <strong>{t.name}</strong>
                        <span className="badge badge-medium" style={{ marginLeft: '6px', fontSize: '10px' }}>{t.team_type}</span>
                      </div>
                      <button type="button" disabled={submitting} onClick={() => handleRemoveTeam(t.id)} className="btn-secondary" aria-label="Remove" style={{ padding: '3px 7px' }}>
                        <Trash2 size={12} />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {tab === 'email' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              <form onSubmit={handleSaveRoute} className="ops-card" style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <div style={{ fontWeight: 700, fontSize: '13.5px' }}>Module Email Routing (To / CC)</div>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
                  <select value={routeModId} onChange={(e) => setRouteModId(e.target.value)} style={{ height: '34px', padding: '0 8px', fontSize: '12.5px' }}>
                    <option value="">Project Default (All Modules)</option>
                    {(modsRes?.data || []).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                  </select>
                  <input type="text" required value={routeLeader} onChange={(e) => setRouteLeader(e.target.value)} placeholder="Owner / Leader Name" style={{ height: '34px', padding: '0 10px', fontSize: '12.5px' }} />
                </div>
                <input type="text" value={routeTo} onChange={(e) => setRouteTo(e.target.value)} placeholder="To emails (comma-separated)" style={{ height: '34px', padding: '0 10px', fontSize: '12.5px' }} />
                <div style={{ display: 'flex', gap: '8px' }}>
                  <input type="text" value={routeCc} onChange={(e) => setRouteCc(e.target.value)} placeholder="CC emails (comma-separated)" style={{ flex: 1, height: '34px', padding: '0 10px', fontSize: '12.5px' }} />
                  <button type="submit" disabled={submitting} className="btn-primary"><Save size={13} /> Save Rule</button>
                </div>
              </form>

              <div className="ops-card" style={{ padding: 0 }}>
                <table className="ops-table">
                  <thead><tr><th>Module</th><th>Leader</th><th>To</th><th>CC</th></tr></thead>
                  <tbody>
                    {(routesRes?.data || []).map((r) => (
                      <tr key={r.id}>
                        <td style={{ fontWeight: 600 }}>{r.module_name}</td>
                        <td>{r.leader_name}</td>
                        <td style={{ fontSize: '12px' }}>{r.to_emails.join(', ')}</td>
                        <td style={{ fontSize: '12px' }}>{r.cc_emails.join(', ') || '—'}</td>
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
  );
};
