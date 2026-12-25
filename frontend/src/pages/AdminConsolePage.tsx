import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, Edit3, FolderPlus, MoreHorizontal, Search, Trash2 } from 'lucide-react';
import { apiFetch, ProjectItem } from '../lib/api';
import { PAGE_NAMES, ticketsLink } from '../lib/access';
import { useStaggerEntrance } from '../lib/motion';
import { FlagBadge, FormError, QueryCard } from '../components/Feedback';
import { useAuth } from '../context/AuthContext';
import { useConfirm } from '../lib/confirm';
import { projectStatusBadge, useOptions } from '../lib/options';
import { refreshTicketData } from '../lib/refresh';
import { usePagedList } from '../lib/usePagedList';
import { Pager } from '../components/ListControls';
import { ProjectFormModal } from '../components/ProjectFormModal';
import { MenuItem, Popover } from '../components/Popover';
import { BreachedCount, SlaAlerts } from '../components/SlaControls';
import { Tabs } from '../components/Tabs';
import { useSubmit } from '../lib/useSubmit';

export const AdminConsolePage: React.FC<{ onSelectTicket: (id: string) => void }> = ({ onSelectTicket }) => {
  const confirm = useConfirm();
  const navigate = useNavigate();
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
      <div className="adm-anim" style={{ marginBottom: '16px' }}>
        <h1 style={{ fontSize: '23px', fontWeight: 700 }}>{PAGE_NAMES.admin}</h1>
        <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>Open a project to see its tickets, modules, categories, people and email alerts.</p>
      </div>

      <div className="adm-anim" style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap', marginBottom: '16px' }}>
        <div style={{ position: 'relative', flex: '1 1 220px' }}>
          <Search size={14} color="var(--text-subtle)" style={{ position: 'absolute', left: '10px', top: '11px' }} />
          <input
            type="search"
            aria-label="Search projects"
            title="Searches code, name, client and status"
            placeholder="Search projects"
            value={list.search}
            onChange={(e) => list.setSearch(e.target.value)}
            style={{ width: '100%', height: '36px', paddingLeft: '32px', paddingRight: '10px', fontSize: '12.5px' }}
          />
        </div>
        <Tabs items={[{ key: '', label: 'All' }, ...choices('space_types').map((c) => ({ key: c.value, label: c.label }))]} value={spaceFilter} onChange={setSpaceFilter} />
        {canCreate && (
          <button type="button" onClick={() => setFormFor('new')} className="btn-primary">
            <FolderPlus size={14} /> New Project
          </button>
        )}
      </div>

      <SlaAlerts onSelectTicket={onSelectTicket} />
      <div style={{ marginBottom: error ? '14px' : 0 }}><FormError message={error} /></div>

      {!projectsRes ? (
        <QueryCard query={projectsQuery} />
      ) : projects.length === 0 && !spaceFilter ? (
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
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {list.visible.map((p) => (
              // The mouse can click anywhere in the row, the keyboard uses the links and buttons in it
              <div key={p.id} data-space={p.space_type} className="ops-card project-row adm-anim" onClick={(e) => { if (!(e.target as Element).closest('a, button')) navigate(`/projects/${p.slug}`); }}>
                <div className="project-row-name">
                  <span className="project-code font-mono">{p.code}</span>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '7px', flexWrap: 'wrap' }}>
                      <h2 style={{ fontSize: '15px', fontWeight: 700 }}>{p.name}</h2>
                      <FlagBadge flag={p.project_flag} />
                      {p.status !== 'active' && <span className={projectStatusBadge(p.status)}>{labelOf('project_statuses', p.status)}</span>}
                    </div>
                    <div style={{ fontSize: '12.5px', color: 'var(--text-subtle)' }}>{p.client_org_name || (p.space_type && labelOf('space_types', p.space_type))}</div>
                  </div>
                </div>

                <div style={{ display: 'flex', gap: '5px', flexWrap: 'wrap' }}>
                  {p.teams.map((t) => <span key={t.id} className="badge badge-normal">{t.name}</span>)}
                  {p.teams.length === 0 && <span className="badge badge-normal">No team</span>}
                </div>

                <div className="project-row-counts">
                  <BreachedCount count={p.stats.sla_breached} />
                  <span>
                    <Link to={ticketsLink(p.id, { is_closed: 'false' })}>{p.stats.open} Open</Link>
                    {' · '}
                    <Link to={ticketsLink(p.id, { is_closed: 'false', only_blocked: 'true' })} style={p.stats.blocked > 0 ? { color: 'var(--urgent-text)', fontWeight: 600 } : undefined}>{p.stats.blocked} Blocked</Link>
                    {' · '}
                    <Link to={ticketsLink(p.id, { is_closed: 'true' })}>{p.stats.closed} Closed</Link>
                  </span>
                </div>

                <div style={{ display: 'flex', gap: '6px', alignItems: 'center' }}>
                  <Link to={`/projects/${p.slug}`} aria-label={`Open ${p.name}`} className="btn-secondary" style={{ textDecoration: 'none' }}>
                    Open <ArrowRight size={13} />
                  </Link>
                  {(canEdit || canDelete) && (
                    <Popover label={`More actions for ${p.name}`} align="right" trigger={<MoreHorizontal size={15} />}>
                      {(close) => (
                        <>
                          {canEdit && <MenuItem onClick={() => { close(); setFormFor(p); }}><span className="cell-line"><Edit3 size={13} /> Edit</span></MenuItem>}
                          {canDelete && <MenuItem danger disabled={submitting} onClick={() => { close(); void handleDelete(p); }}><span className="cell-line"><Trash2 size={13} /> Delete</span></MenuItem>}
                        </>
                      )}
                    </Popover>
                  )}
                </div>
              </div>
            ))}
            {list.total === 0 && <p className="ops-card" style={{ textAlign: 'center', color: 'var(--text-subtle)' }}>No matching projects.</p>}
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: '12px' }}>
            <Pager page={list.page} pages={list.pages} total={list.total} onPage={list.setPage} />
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
