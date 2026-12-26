import React, { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Clock, Save } from 'lucide-react';
import { apiFetch, ProjectStats, SpaceType } from '../lib/api';
import { Link } from 'react-router-dom';
import { CLIENT_TEXT_HINT } from '../lib/access';
import { useGuardedClose } from '../lib/confirm';
import { useOptions } from '../lib/options';
import { projectCounts } from '../lib/projectCounts';
import { refreshTicketData } from '../lib/refresh';
import { useSubmit } from '../lib/useSubmit';
import { FormError } from './Feedback';

interface Props {
  project: { id: string; status: string; space_type?: SpaceType | null; health_summary?: string | null };
  stats: ProjectStats;
  editing: boolean;
  onDone: () => void;
}

/** Ticket counts, the status text for the client, and tickets that are late. */
export const ProjectHealth: React.FC<Props> = ({ project, stats, editing, onDone }) => (
  <>
    <div className="metric-strip">
      {projectCounts(project.id, stats).map((c) => (
        <Link key={c.label} to={c.to} title={`Show these tickets: ${c.label}`}>
          <strong style={{ color: c.color }}>{c.value}</strong> {c.label}
        </Link>
      ))}
    </div>

    {editing ? (
      <StatusForm project={project} onDone={onDone} />
    ) : (
      <div style={{ fontSize: '12.5px', color: 'var(--text-muted)', padding: '10px', borderRadius: '8px', backgroundColor: 'var(--bg-card-subtle)' }}>
        <strong style={{ display: 'block', fontSize: '11px', color: 'var(--text-subtle)', marginBottom: '2px' }}>
          {project.space_type === 'internal' ? 'PROJECT STATUS' : 'STATUS TEXT FOR THE CLIENT'}
        </strong>
        {project.health_summary || 'No status update yet.'}
      </div>
    )}

    {stats.sla_breached > 0 && (
      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '11.5px', color: 'var(--urgent-text)' }}>
        <Clock size={13} />
        <span>{stats.sla_breached} open ticket(s) past the time limit</span>
      </div>
    )}
  </>
);

/** Changes the status of a project and the text about it. */
export const StatusForm: React.FC<Pick<Props, 'project' | 'onDone'>> = ({ project, onDone }) => {
  const queryClient = useQueryClient();
  const { choices } = useOptions();
  const { submit, submitting, error } = useSubmit();
  const [summary, setSummary] = useState(project.health_summary || '');
  const [status, setStatus] = useState(project.status);
  const guardedClose = useGuardedClose(onDone);
  const unsaved = summary !== (project.health_summary || '') || status !== project.status;

  const save = () =>
    submit(async () => {
      await apiFetch(`/projects/${project.id}`, { method: 'PATCH', body: JSON.stringify({ health_summary: summary.trim() || null, status }) });
      await refreshTicketData(queryClient);
      onDone();
    });

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', padding: '10px', borderRadius: '8px', backgroundColor: 'var(--bg-card-subtle)' }}>
      <select aria-label="Project status" value={status} onChange={(e) => setStatus(e.target.value)} style={{ height: '32px', padding: '0 8px' }}>
        {choices('project_statuses').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
      </select>
      <textarea rows={2} aria-label={project.space_type === 'internal' ? 'Status text' : 'Status text for the client'} value={summary} onChange={(e) => setSummary(e.target.value)} style={{ padding: '6px 8px', fontSize: '12.5px' }} />
      {project.space_type !== 'internal' && <small style={{ color: 'var(--text-subtle)' }}>{CLIENT_TEXT_HINT}</small>}
      <FormError message={error} />
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '6px' }}>
        <button type="button" className="btn-secondary" onClick={() => guardedClose(unsaved)}>Cancel</button>
        <button type="button" className="btn-primary" disabled={submitting} onClick={save}><Save size={12} /> {submitting ? 'Saving...' : 'Save'}</button>
      </div>
    </div>
  );
};
