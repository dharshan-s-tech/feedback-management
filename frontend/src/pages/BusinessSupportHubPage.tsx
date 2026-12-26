import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Edit3, FolderGit2, LayoutGrid, Table2 } from 'lucide-react';
import { apiFetch, ProjectStats, SpaceType } from '../lib/api';
import { PAGE_NAMES } from '../lib/access';
import { useGuardedClose } from '../lib/confirm';
import { useStaggerEntrance } from '../lib/motion';
import { projectStatusBadge, useOptions } from '../lib/options';
import { projectCounts } from '../lib/projectCounts';
import { usePagedList } from '../lib/usePagedList';
import { useAuth } from '../context/AuthContext';
import { ListControls } from '../components/ListControls';
import { EmptyState, QueryCard } from '../components/Feedback';
import { HoverCard } from '../components/HoverCard';
import { ProjectHealth, StatusForm } from '../components/ProjectHealth';
import { BreachedCount } from '../components/SlaControls';
import { Tabs } from '../components/Tabs';

interface HubProjectCard {
  id: string;
  project_flag: number;
  code: string;
  slug: string;
  name: string;
  space_type: SpaceType;
  client_org_name?: string | null;
  status: string;
  health_summary?: string | null;
  teams: string[];
  metrics: ProjectStats;
  recent_meetings: Array<{ id: string; title: string; meeting_date: string }>;
}

const VIEWS = [
  { key: 'cards', label: 'Cards', icon: LayoutGrid },
  { key: 'table', label: 'Table', icon: Table2 },
] as const;
type View = (typeof VIEWS)[number]['key'];

const small = { padding: '4px 10px', fontSize: '11.5px', whiteSpace: 'nowrap', flexShrink: 0, textDecoration: 'none' } as const;

export const BusinessSupportHubPage: React.FC = () => {
  const canEdit = useAuth().hasPermission('project:configure');
  const { choices, labelOf } = useOptions();
  const [spaceFilter, setSpaceFilter] = useState('');
  const [editing, setEditing] = useState<string[]>([]);  // several may be open, so that no typed text is lost
  const [view, setView] = useState<View>('cards');
  const switchView = useGuardedClose(() => {
    setEditing([]);
    setView(view === 'cards' ? 'table' : 'cards');
  });
  const startEdit = (id: string) => setEditing((ids) => [...ids.filter((x) => x !== id), id]);
  const endEdit = (id: string) => setEditing((ids) => ids.filter((x) => x !== id));

  const hubQuery = useQuery({
    queryKey: ['bs-hub'],
    queryFn: () => apiFetch<{ projects: HubProjectCard[] }>('/dashboards/business-support'),
  });

  const projects = (hubQuery.data?.projects || []).filter((p) => !spaceFilter || p.space_type === spaceFilter);
  const list = usePagedList(projects, (p) => `${p.code} ${p.name} ${p.client_org_name ?? ''} ${labelOf('project_statuses', p.status)} ${p.teams.join(' ')}`);
  const animRef = useStaggerEntrance('.bs-card', [projects.length, spaceFilter, view]);

  const statusOf = (p: HubProjectCard) => <span className={projectStatusBadge(p.status)}>{labelOf('project_statuses', p.status)}</span>;
  const editButton = (p: HubProjectCard) => canEdit && (
    <button type="button" className="btn-secondary" style={small} onClick={() => startEdit(p.id)}><Edit3 size={12} /> Update Status</button>
  );
  const openButton = (p: HubProjectCard) => <Link to={`/projects/${p.slug}`} className="btn-secondary" style={small}>Open Tickets →</Link>;
  const footerOf = (p: HubProjectCard) => [
    `Teams: ${p.teams.join(', ') || 'None assigned'}`,
    ...(p.recent_meetings.length > 0 ? [`Recent meetings: ${p.recent_meetings.map((m) => `${m.title} (${new Date(m.meeting_date).toLocaleDateString()})`).join(', ')}`] : []),
  ];

  return (
    <div ref={animRef} className="page-canvas">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '20px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '23px', fontWeight: 700 }}>{PAGE_NAMES.support}</h1>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
            See how every project is doing, what needs attention, and tell clients the current status.
          </p>
        </div>

        <Tabs items={[{ key: '', label: 'All' }, ...choices('space_types').map((c) => ({ key: c.value, label: c.label }))]} value={spaceFilter} onChange={setSpaceFilter} />
      </div>

      {!hubQuery.data && <QueryCard query={hubQuery} />}
      {hubQuery.data && <ListControls list={list} placeholder="Search project, client, status or team">
        <Tabs items={VIEWS} value={view} onChange={(next) => { if (next !== view) void switchView(editing.length > 0); }} />
      </ListControls>}
      {hubQuery.data && list.total === 0 && (
        <EmptyState icon={FolderGit2} title="No projects to show" text="Projects appear here once you can see them. Clear the search if you are looking for a certain one." />
      )}

      {view === 'cards' ? (
        <div className="pulse-grid">
          {list.visible.map((p) => (
            <div key={p.id} className="ops-card ops-card-lift bs-card" style={{ display: 'flex', flexDirection: 'column', gap: '12px', minWidth: 0 }}>
              <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'flex-start', gap: '10px' }}>
                <div style={{ flex: '1 1 170px', minWidth: 0, overflowWrap: 'anywhere' }}>
                  <div style={{ fontSize: '11.5px', color: 'var(--text-subtle)' }}>Flag {p.project_flag} · {p.code} · {labelOf('space_types', p.space_type)}</div>
                  <h2 style={{ fontSize: '16px', fontWeight: 700 }}>{p.name}</h2>
                  {p.client_org_name && <div style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>Client: {p.client_org_name}</div>}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0 }}>{statusOf(p)}{editButton(p)}</div>
              </div>

              <ProjectHealth project={p} stats={p.metrics} editing={editing.includes(p.id)} onDone={() => endEdit(p.id)} />

              <div style={{ marginTop: 'auto', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', fontSize: '12px', color: 'var(--text-subtle)' }}>
                <span className="one-line" title={footerOf(p).join('\n')}>{footerOf(p).join(' · ')}</span>
                {openButton(p)}
              </div>
            </div>
          ))}
        </div>
      ) : list.total > 0 && (
        <div className="ops-card" style={{ padding: 0, overflowX: 'auto' }}>
          <table className="ops-table pulse-table">
            <thead>
              <tr>
                <th>Project</th>
                <th>Space</th>
                <th>Open</th>
                <th>Blocked</th>
                <th>Review</th>
                <th>Closed</th>
                <th>Status Summary</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {list.visible.map((p) => {
                const full = (children: React.ReactNode) => (
                  <HoverCard title={p.name} text={p.client_org_name && `Client: ${p.client_org_name}`} notes={[{ label: 'Status summary', text: p.health_summary || 'No status update yet.' }, { label: 'Details', text: footerOf(p).join('\n') }]}>{children}</HoverCard>
                );
                return (
                  <React.Fragment key={p.id}>
                    <tr>
                      <td>{full(<span className="cell-line"><Link to={`/projects/${p.slug}`} className="one-line" style={{ color: 'inherit', fontWeight: 600 }}>{p.name}</Link><BreachedCount count={p.metrics.sla_breached} /></span>)}</td>
                      <td style={{ whiteSpace: 'nowrap' }}>{labelOf('space_types', p.space_type)}</td>
                      {projectCounts(p.id, p.metrics).map((c) => (
                        <td key={c.label}><Link to={c.to} title={`Show these tickets: ${c.label}`} style={{ color: c.color ?? 'inherit', fontWeight: 600 }}>{c.value}</Link></td>
                      ))}
                      <td data-column="summary">{full(<span className="cell-line">{statusOf(p)}<span className="one-line">{p.health_summary || 'No status update yet.'}</span></span>)}</td>
                      <td><span className="ops-table-actions">{editButton(p)}{openButton(p)}</span></td>
                    </tr>
                    {editing.includes(p.id) && <tr><td colSpan={8}><StatusForm project={p} onDone={() => endEdit(p.id)} /></td></tr>}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
