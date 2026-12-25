import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Edit3, FolderOpen, FolderPlus, Trash2 } from 'lucide-react';
import { apiFetch, ProjectItem } from '../lib/api';
import { PAGE_NAMES, ticketsLink } from '../lib/access';
import { useStaggerEntrance } from '../lib/motion';
import { FlagBadge, FormError, QueryCard, SpaceBadge } from '../components/Feedback';
import { useAuth } from '../context/AuthContext';
import { useConfirm } from '../lib/confirm';
import { projectStatusBadge, useOptions } from '../lib/options';
import { refreshTicketData } from '../lib/refresh';
import { usePagedList } from '../lib/usePagedList';
import { ListControls } from '../components/ListControls';
import { ProjectFormModal } from '../components/ProjectFormModal';
import { BreachedCount, SlaAlerts } from '../components/SlaControls';
import { Tabs } from '../components/Tabs';
import { useSubmit } from '../lib/useSubmit';

export const AdminConsolePage: React.FC<{ onSelectTicket: (id: string) => void }> = ({ onSelectTicket }) => {
  const confirm = useConfirm();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();
  const { choices, labelOf } = useOptions();
  const { submit, submitting, error } = useSubmit();
  const canCreate = hasPermission('project:create');
  const canEdit = hasPermission('project:configure');
  const canDelete = hasPermission('project:delete');
  const [spaceFilter, setSpaceFilter] = useState('');
  // null = closed, 'new' = create, otherwise the project to edit
  const [formFor, setFormFor] = useState<ProjectItem | 'new' | null>(null);

  const projectsQuery = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });

  const projectsRes = projectsQuery.data;
  const projects = (projectsRes?.data || []).filter((p) => !spaceFilter || p.space_type === spaceFilter);
  const list = usePagedList(projects, (p) => `${p.code} ${p.name} ${p.client_org_name ?? ''} ${labelOf('project_statuses', p.status)}`);
  const animRef = useStaggerEntrance('.adm-anim', [projects.length, spaceFilter]);

  const handleDelete = async (p: ProjectItem) => {
    const confirmed = await confirm({
      title: `Delete ${p.name}`,
      text: `This permanently deletes the project with its ${p.stats.total} ticket(s), files and settings. To keep them, set its status to archived instead.`,
      confirmLabel: 'Delete project',
      typeToConfirm: p.code,
    });
    if (!confirmed) return;
    return submit(async () => {
      await apiFetch(`/projects/${p.id}`, { method: 'DELETE' });
      await refreshTicketData(queryClient);
    });
  };

  return (
    <div ref={animRef} className="page-canvas">
      <div className="adm-anim" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '20px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '23px', fontWeight: 700 }}>{PAGE_NAMES.admin}</h1>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
            All projects you can manage. <strong>Edit</strong> changes a project's details, <strong>Open</strong> shows its tickets, modules, categories, people, and email alerts.
          </p>
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <Tabs items={[{ key: '', label: 'All' }, ...choices('space_types').map((c) => ({ key: c.value, label: c.label }))]} value={spaceFilter} onChange={setSpaceFilter} />
          {canCreate && (
            <button type="button" onClick={() => setFormFor('new')} className="btn-primary">
              <FolderPlus size={14} /> New Project
            </button>
          )}
        </div>
      </div>

      <SlaAlerts onSelectTicket={onSelectTicket} />
      <div style={{ marginBottom: error ? '14px' : 0 }}><FormError message={error} /></div>

      {!projectsRes ? (
        <QueryCard query={projectsQuery} />
      ) : projects.length === 0 ? (
        <div className="ops-card adm-anim" style={{ textAlign: 'center', padding: '42px 24px' }}>
          <div style={{ fontSize: '16px', fontWeight: 700, marginBottom: '6px' }}>No projects yet</div>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)', marginBottom: '16px' }}>
            Create your first project, then add modules and people to it.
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
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 330px), 1fr))', gap: '16px' }}>
          {list.visible.map((p) => (
            <div key={p.id} className="ops-card ops-card-lift adm-anim" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '8px' }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '7px', marginBottom: '4px', flexWrap: 'wrap' }}>
                    <FlagBadge flag={p.project_flag} />
                    <span className="font-mono" style={{ fontSize: '11.5px', fontWeight: 700, color: 'var(--primary)' }}>{p.code}</span>
                    <SpaceBadge space={p.space_type} />
                    {p.status !== 'active' && <span className={projectStatusBadge(p.status)}>{labelOf('project_statuses', p.status)}</span>}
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
                  {canDelete && (
                    <button type="button" disabled={submitting} onClick={() => handleDelete(p)} aria-label={`Delete ${p.name}`} title="Delete project" className="btn-secondary" style={{ padding: '5px 8px', fontSize: '12px' }}>
                      <Trash2 size={13} />
                    </button>
                  )}
                  <Link to={`/projects/${p.slug}`} className="btn-secondary" style={{ padding: '5px 10px', fontSize: '12px', textDecoration: 'none' }}>
                    <FolderOpen size={13} /> Open
                  </Link>
                </div>
              </div>

              <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                Teams: <strong>{p.teams.map((t) => t.name).join(', ') || 'None yet'}</strong>
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px', paddingTop: '10px', borderTop: '1px solid var(--border-subtle)' }}>
                <span><Link to={ticketsLink(p.id, { is_closed: 'false' })} style={{ color: 'inherit' }}>Open: <strong>{p.stats.open}</strong></Link> · <Link to={ticketsLink(p.id, { is_closed: 'false', only_blocked: 'true' })} style={{ color: 'inherit' }}>Blocked: <strong style={{ color: p.stats.blocked > 0 ? 'var(--urgent-dot)' : 'inherit' }}>{p.stats.blocked}</strong></Link></span>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', color: 'var(--text-subtle)' }}>
                  <BreachedCount count={p.stats.sla_breached} /> <Link to={ticketsLink(p.id, { is_closed: 'true' })} style={{ color: 'inherit' }}>{p.stats.closed} closed</Link>
                </span>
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
    </div>
  );
};
