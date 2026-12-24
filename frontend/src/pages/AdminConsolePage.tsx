import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Edit3, FolderPlus, Settings2 } from 'lucide-react';
import { apiFetch, ProjectItem } from '../lib/api';
import { useStaggerEntrance } from '../lib/motion';
import { QueryCard } from '../components/Feedback';
import { useAuth } from '../context/AuthContext';
import { useOptions } from '../lib/options';
import { refreshTicketData } from '../lib/refresh';
import { usePagedList } from '../lib/usePagedList';
import { ListControls } from '../components/ListControls';
import { ProjectFormModal } from '../components/ProjectFormModal';
import { ProjectManageModal } from '../components/ProjectManageModal';

export const AdminConsolePage: React.FC = () => {
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();
  const { labelOf } = useOptions();
  const canCreate = hasPermission('project:create');
  const canEdit = hasPermission('project:configure');
  const [spaceFilter, setSpaceFilter] = useState<'all' | 'external' | 'internal'>('all');
  // null = closed, 'new' = create, otherwise the project to edit
  const [formFor, setFormFor] = useState<ProjectItem | 'new' | null>(null);
  const [managingId, setManagingId] = useState<string | null>(null);

  const projectsQuery = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });

  const projectsRes = projectsQuery.data;
  // Looked up on every render, so the open window follows changes such as attached teams
  const managingProject = projectsRes?.data.find((p) => p.id === managingId);
  const projects = (projectsRes?.data || []).filter((p) => spaceFilter === 'all' || p.space_type === spaceFilter);
  const list = usePagedList(projects, (p) => `${p.code} ${p.name} ${p.client_org_name ?? ''} ${labelOf('project_statuses', p.status)}`);
  const animRef = useStaggerEntrance('.adm-anim', [projects.length, spaceFilter]);

  return (
    <div ref={animRef} className="page-canvas">
      <div className="adm-anim" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '20px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '23px', fontWeight: 700 }}>Projects</h1>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
            Manage Internal and External projects. <strong>Edit</strong> changes a project's details, <strong>Manage</strong> configures its modules, categories, people, and email alerts.
          </p>
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          {(['all', 'external', 'internal'] as const).map((sp) => (
            <button
              key={sp}
              type="button"
              onClick={() => setSpaceFilter(sp)}
              className={spaceFilter === sp ? 'btn-primary' : 'btn-secondary'}
            >
              {sp === 'all' ? 'All Spaces' : sp === 'external' ? 'External (Clients)' : 'Internal (Teams)'}
            </button>
          ))}
          {canCreate && (
            <button type="button" onClick={() => setFormFor('new')} className="btn-primary">
              <FolderPlus size={14} /> New Project
            </button>
          )}
        </div>
      </div>

      {!projectsRes ? (
        <QueryCard query={projectsQuery} />
      ) : projects.length === 0 ? (
        <div className="ops-card adm-anim" style={{ textAlign: 'center', padding: '42px 24px' }}>
          <div style={{ fontSize: '16px', fontWeight: 700, marginBottom: '6px' }}>No projects yet</div>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)', marginBottom: '16px' }}>
            Create your first External (client) or Internal (team) project to start adding modules and assigning teams.
          </p>
          {canCreate && (
            <button type="button" onClick={() => setFormFor('new')} className="btn-primary">
              <FolderPlus size={14} /> Create First Project
            </button>
          )}
        </div>
      ) : (
        <>
        <ListControls list={list} placeholder="Search code, name, client or status" />
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(330px, 1fr))', gap: '16px' }}>
          {list.visible.map((p) => (
            <div key={p.id} className="ops-card adm-anim" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '7px', marginBottom: '4px' }}>
                    <span className="font-mono" style={{ fontSize: '11.5px', fontWeight: 700, color: 'var(--primary)' }}>{p.code}</span>
                    <span className={`badge ${p.space_type === 'external' ? 'badge-progress' : 'badge-medium'}`}>
                      {p.space_type.toUpperCase()}
                    </span>
                    {p.status !== 'active' && <span className="badge badge-high">{labelOf('project_statuses', p.status)}</span>}
                  </div>
                  <h2 style={{ fontSize: '17px', fontWeight: 700 }}>{p.name}</h2>
                  {p.client_org_name && <div style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>{p.client_org_name}</div>}
                </div>

                <div style={{ display: 'flex', gap: '6px' }}>
                  {canEdit && (
                    <button type="button" onClick={() => setFormFor(p)} className="btn-secondary" style={{ padding: '5px 10px', fontSize: '12px' }}>
                      <Edit3 size={13} /> Edit
                    </button>
                  )}
                  <button type="button" onClick={() => setManagingId(p.id)} className="btn-secondary" style={{ padding: '5px 10px', fontSize: '12px' }}>
                    <Settings2 size={13} /> Manage
                  </button>
                </div>
              </div>

              <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                Teams: <strong>{p.teams.map((t) => t.name).join(', ') || 'None yet'}</strong>
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px', paddingTop: '10px', borderTop: '1px solid var(--border-subtle)' }}>
                <span>Open: <strong>{p.stats.open}</strong> · Blocked: <strong style={{ color: p.stats.blocked > 0 ? 'var(--urgent-dot)' : 'inherit' }}>{p.stats.blocked}</strong></span>
                <span style={{ color: 'var(--text-subtle)' }}>{p.stats.closed} closed</span>
              </div>
            </div>
          ))}
        </div>
        </>
      )}

      {formFor && (
        <ProjectFormModal
          project={formFor === 'new' ? undefined : formFor}
          onClose={() => setFormFor(null)}
          onSaved={async () => {
            await refreshTicketData(queryClient);
            setFormFor(null);
          }}
        />
      )}

      {managingProject && (
        <ProjectManageModal
          project={managingProject}
          onClose={() => setManagingId(null)}
        />
      )}
    </div>
  );
};
