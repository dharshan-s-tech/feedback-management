import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Activity, ArrowLeft, Calendar, Clock, Edit3, FolderGit2, Layers, ListChecks, Mail, Plus, Users } from 'lucide-react';
import { apiFetch, ProjectDetail } from '../lib/api';
import { HOME_NAMES, landingRoute } from '../lib/access';
import { projectStatusBadge, useOptions } from '../lib/options';
import { useStaggerEntrance, useTabPanelTransition } from '../lib/motion';
import { useAuth } from '../context/AuthContext';
import { FlagBadge, QueryCard, SpaceBadge } from '../components/Feedback';
import { ProjectHealth } from '../components/ProjectHealth';
import { ProjectSetup } from '../components/ProjectSetup';
import { SlaTimerList, SlaTimersModal } from '../components/SlaControls';
import { Tabs } from '../components/Tabs';
import { FeedbackWorkspacePage } from './FeedbackWorkspacePage';

// Without a permission a tab is for all staff
const TABS = [
  { key: 'tickets', label: 'Tickets', icon: ListChecks },
  { key: 'health', label: 'Project Health', icon: Activity },
  { key: 'taxonomies', label: 'Modules & Categories', icon: Layers, permission: 'taxonomy:manage' },
  { key: 'people', label: 'People & Teams', icon: Users, permission: 'project:assign_members' },
  { key: 'email', label: 'Email Alerts', icon: Mail, permission: 'email_route:manage' },
] as const;
type TabKey = (typeof TABS)[number]['key'];

export const ProjectDetailPage: React.FC<{
  onSelectTicket: (id: string) => void;
  onRaiseForProject: (projectId: string) => void;
}> = ({ onSelectTicket, onRaiseForProject }) => {
  const { projectSlug = '' } = useParams();
  const navigate = useNavigate();
  const { user, hasPermission, previewRole } = useAuth();
  const { labelOf } = useOptions();
  const archetype = user!.role.dashboard_archetype;
  const isClient = archetype === 'client';
  const [tab, setTab] = useState<TabKey>('tickets');

  const query = useQuery({
    queryKey: ['project-detail', projectSlug],
    queryFn: () => apiFetch<{ project: ProjectDetail }>(`/projects/${encodeURIComponent(projectSlug)}`),
    // Keeps the page while a renamed project moves to its new address
    placeholderData: (previous) => previous,
  });
  const project = query.data?.project;
  const slug = project?.slug;
  useEffect(() => {
    if (slug && slug !== projectSlug && !query.isPlaceholderData) navigate(`/projects/${slug}`, { replace: true });
  }, [slug, projectSlug, query.isPlaceholderData, navigate]);

  const animRef = useStaggerEntrance('.pd-anim', [project?.id]);
  const panelRef = useTabPanelTransition(tab);

  if (!project) {
    return (
      <div className="page-canvas">
        <QueryCard query={query} />
        <Link to={landingRoute(archetype)} className="btn-secondary" style={{ textDecoration: 'none' }}><ArrowLeft size={14} /> Back</Link>
      </div>
    );
  }

  const can = (permission: string) => previewRole ? hasPermission(permission) : project.has_all_permissions || project.effective_permissions.includes(permission);
  const tabs = TABS.filter((t) => (isClient ? t.key === 'tickets' : !('permission' in t) || can(t.permission)));

  return (
    <div ref={animRef} className="page-canvas">
      <div className="pd-anim" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '16px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <nav aria-label="Breadcrumb" style={{ fontSize: '12.5px', color: 'var(--text-subtle)', marginBottom: '8px' }}>
            <Link to={landingRoute(archetype)} style={{ color: 'var(--primary)' }}>{HOME_NAMES[archetype]}</Link> / <span aria-current="page">{project.name}</span>
          </nav>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px', flexWrap: 'wrap' }}>
            <FlagBadge flag={project.project_flag} />
            <span className="font-mono" style={{ fontSize: '12px', fontWeight: 700, color: 'var(--primary)' }}>{project.code}</span>
            <SpaceBadge space={project.space_type} />
            <span className={projectStatusBadge(project.status)}>{labelOf('project_statuses', project.status)}</span>
          </div>
          <h1 style={{ fontSize: '23px', fontWeight: 700 }}>{project.name}</h1>
          {project.client_org_name && <div style={{ fontSize: '12.5px', color: 'var(--text-subtle)' }}>{project.client_org_name}</div>}
        </div>
        {(can('ticket:create_client') || (!isClient && can('ticket:create_internal'))) && (
          <button type="button" onClick={() => onRaiseForProject(project.id)} className="btn-primary">
            <Plus size={14} /> {isClient ? 'Send Feedback' : 'New Ticket'}
          </button>
        )}
      </div>

      {tabs.length > 1 && <div className="pd-anim" style={{ marginBottom: '18px' }}><Tabs items={tabs} value={tab} onChange={setTab} /></div>}

      <div ref={panelRef}>
        {tab === 'tickets' && <FeedbackWorkspacePage key={project.id} lockedProjectId={project.id} onSelectTicket={onSelectTicket} />}
        {tab === 'health' && <HealthTab project={project} canEdit={can('project:configure')} />}
        {tab !== 'tickets' && tab !== 'health' && <ProjectSetup key={project.id} project={project} tab={tab} />}
      </div>
    </div>
  );
};

const cardTitle = { fontWeight: 700, fontSize: '13.5px', display: 'flex', alignItems: 'center', gap: '6px' } as const;
const card = { display: 'flex', flexDirection: 'column', gap: '12px' } as const;

const HealthTab: React.FC<{ project: ProjectDetail; canEdit: boolean }> = ({ project, canEdit }) => {
  const { labelOf } = useOptions();
  const [editing, setEditing] = useState(false);
  const [editingTimers, setEditingTimers] = useState(false);
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div className="ops-card" style={card}>
        {canEdit && !editing && (
          <button type="button" className="btn-secondary" style={{ alignSelf: 'flex-end' }} onClick={() => setEditing(true)}><Edit3 size={13} /> Update Status</button>
        )}
        <ProjectHealth project={project} stats={project.stats} editing={editing} onDone={() => setEditing(false)} />
      </div>
      <div className="ops-card" style={card}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
          <div style={cardTitle}><Clock size={14} color="var(--primary)" /> Time Limits (SLA)</div>
          {canEdit && <button type="button" className="btn-secondary" onClick={() => setEditingTimers(true)}><Edit3 size={13} /> Edit Time Limits</button>}
        </div>
        <SlaTimerList timers={project.sla_minutes} />
      </div>
      {editingTimers && <SlaTimersModal project={project} onClose={() => setEditingTimers(false)} />}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 320px), 1fr))', gap: '16px' }}>
        <div className="ops-card" style={card}>
          <div style={cardTitle}><FolderGit2 size={14} color="var(--primary)" /> Teams ({project.teams.length})</div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', fontSize: '12.5px', color: 'var(--text-subtle)' }}>
            {project.teams.length === 0 && 'No teams assigned yet.'}
            {project.teams.map((t) => <span key={t.id} className="badge badge-medium">{t.name} · {labelOf('team_types', t.team_type)}</span>)}
          </div>
        </div>
        <div className="ops-card" style={card}>
          <div style={cardTitle}><Calendar size={14} color="var(--primary)" /> Recent Meeting Notes</div>
          {project.recent_meetings.length === 0 && <div style={{ fontSize: '12.5px', color: 'var(--text-subtle)' }}>No meeting notes yet.</div>}
          {project.recent_meetings.map((m) => (
            <div key={m.id} style={{ padding: '8px 10px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', fontSize: '12.5px' }}>
              <div style={{ fontWeight: 600 }}>{m.title}</div>
              <div style={{ fontSize: '11px', color: 'var(--text-subtle)' }}>{new Date(m.meeting_date).toLocaleString()}</div>
              <div style={{ marginTop: '3px', color: 'var(--text-muted)' }}>{m.summary}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
