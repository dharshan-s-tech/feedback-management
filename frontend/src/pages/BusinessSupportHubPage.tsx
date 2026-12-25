import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Edit3, FolderGit2 } from 'lucide-react';
import { apiFetch, ProjectStats, SpaceType } from '../lib/api';
import { PAGE_NAMES } from '../lib/access';
import { useStaggerEntrance } from '../lib/motion';
import { projectStatusBadge, useOptions } from '../lib/options';
import { usePagedList } from '../lib/usePagedList';
import { useAuth } from '../context/AuthContext';
import { ListControls } from '../components/ListControls';
import { EmptyState, FlagBadge, QueryCard, SpaceBadge } from '../components/Feedback';
import { ProjectHealth } from '../components/ProjectHealth';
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

export const BusinessSupportHubPage: React.FC = () => {
  const navigate = useNavigate();
  const canEdit = useAuth().hasPermission('project:configure');
  const { choices, labelOf } = useOptions();
  const [spaceFilter, setSpaceFilter] = useState('');
  const [editing, setEditing] = useState<string[]>([]);  // several cards may be open, so that no typed text is lost

  const hubQuery = useQuery({
    queryKey: ['bs-hub'],
    queryFn: () => apiFetch<{ projects: HubProjectCard[] }>('/dashboards/business-support'),
  });

  const projects = (hubQuery.data?.projects || []).filter((p) => !spaceFilter || p.space_type === spaceFilter);
  const list = usePagedList(projects, (p) => `${p.code} ${p.name} ${p.client_org_name ?? ''} ${labelOf('project_statuses', p.status)} ${p.teams.join(' ')}`);
  const animRef = useStaggerEntrance('.bs-card', [projects.length, spaceFilter]);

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
      {hubQuery.data && <ListControls list={list} placeholder="Search project, client, status or team" />}
      {hubQuery.data && list.total === 0 && (
        <EmptyState icon={FolderGit2} title="No projects to show" text="Projects appear here once you can see them. Clear the search if you are looking for a certain one." />
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(380px, 1fr))', gap: '16px' }}>
        {list.visible.map((p) => (
          <div key={p.id} className="ops-card ops-card-lift bs-card" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px', flexWrap: 'wrap' }}>
                  <FlagBadge flag={p.project_flag} />
                  <span className="font-mono" style={{ fontSize: '11.5px', fontWeight: 700, color: 'var(--primary)' }}>{p.code}</span>
                  <SpaceBadge space={p.space_type} />
                  <span className={projectStatusBadge(p.status)}>
                    {labelOf('project_statuses', p.status)}
                  </span>
                </div>
                <h2 style={{ fontSize: '17px', fontWeight: 700 }}>{p.name}</h2>
                {p.client_org_name && <div style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>Client: {p.client_org_name}</div>}
              </div>
              {canEdit && (
              <button
                type="button"
                className="btn-secondary"
                style={{ padding: '5px 9px', fontSize: '11.5px' }}
                onClick={() => setEditing((ids) => [...ids.filter((id) => id !== p.id), p.id])}
              >
                <Edit3 size={12} /> Update Status
              </button>
              )}
            </div>

            <ProjectHealth project={p} stats={p.metrics} editing={editing.includes(p.id)} onDone={() => setEditing((ids) => ids.filter((id) => id !== p.id))} />

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '12px', color: 'var(--text-subtle)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                <FolderGit2 size={13} />
                <span>Teams: {p.teams.join(', ') || 'None assigned'}</span>
              </div>
              <button type="button" className="btn-secondary" style={{ padding: '4px 10px', fontSize: '11.5px' }} onClick={() => navigate(`/projects/${p.slug}`)}>
                Open Tickets →
              </button>
            </div>

            {p.recent_meetings.length > 0 && (
              <div style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>
                Recent meetings: {p.recent_meetings.map((m) => `${m.title} (${new Date(m.meeting_date).toLocaleDateString()})`).join(', ')}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
