import React, { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, Clock, MessageSquareWarning, Save } from 'lucide-react';
import { apiFetch, ProjectStats } from '../lib/api';
import { useOptions } from '../lib/options';
import { refreshTicketData } from '../lib/refresh';
import { useSubmit } from '../lib/useSubmit';
import { FormError } from './Feedback';

interface Props {
  project: { id: string; status: string; health_summary?: string | null };
  stats: ProjectStats;
  editing: boolean;
  onDone: () => void;
}

const signal = { display: 'flex', alignItems: 'center', gap: '6px', fontSize: '11.5px' } as const;

/** Ticket counts, the status text for the client, and what needs attention. */
export const ProjectHealth: React.FC<Props> = ({ project, stats, editing, onDone }) => {
  const counts = [
    { label: 'Open', value: stats.open },
    { label: 'Blocked', value: stats.blocked, color: stats.blocked > 0 ? 'var(--urgent-text)' : undefined },
    { label: 'Needs Brief', value: stats.needs_translation, color: stats.needs_translation > 0 ? 'var(--high-text)' : undefined },
    { label: 'Closed', value: stats.closed, color: 'var(--resolved-text)' },
  ];
  return (
    <>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '8px' }}>
        {counts.map((c) => (
          <div key={c.label} style={{ padding: '8px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', textAlign: 'center' }}>
            <div style={{ fontSize: '18px', fontWeight: 700, color: c.color }}>{c.value}</div>
            <div style={{ fontSize: '10.5px', color: 'var(--text-subtle)' }}>{c.label}</div>
          </div>
        ))}
      </div>

      {editing ? (
        <StatusForm project={project} onDone={onDone} />
      ) : (
        <div style={{ fontSize: '12.5px', color: 'var(--text-muted)', padding: '10px', borderRadius: '8px', backgroundColor: 'var(--bg-card-subtle)' }}>
          <strong style={{ display: 'block', fontSize: '11px', color: 'var(--text-subtle)', marginBottom: '2px' }}>
            CLIENT-FACING STATUS SUMMARY
          </strong>
          {project.health_summary || 'No status summary published yet.'}
        </div>
      )}

      {stats.blocked > 0 && (
        <div style={{ ...signal, color: 'var(--urgent-text)' }}>
          <AlertTriangle size={13} />
          <span>{stats.blocked} blocked ticket(s) need Business Support / Lead attention</span>
        </div>
      )}
      {stats.needs_translation > 0 && (
        <div style={{ ...signal, color: 'var(--high-text)' }}>
          <MessageSquareWarning size={13} />
          <span>{stats.needs_translation} client ticket(s) awaiting BS translation brief</span>
        </div>
      )}
      {stats.sla_breached > 0 && (
        <div style={{ ...signal, color: 'var(--urgent-text)' }}>
          <Clock size={13} />
          <span>{stats.sla_breached} open ticket(s) past the SLA time</span>
        </div>
      )}
      {stats.blocked === 0 && stats.needs_translation === 0 && stats.sla_breached === 0 && (
        <div style={{ ...signal, color: 'var(--resolved-text)' }}>
          <CheckCircle2 size={13} />
          <span>All client requests translated and unblocked</span>
        </div>
      )}
    </>
  );
};

const StatusForm: React.FC<Pick<Props, 'project' | 'onDone'>> = ({ project, onDone }) => {
  const queryClient = useQueryClient();
  const { choices } = useOptions();
  const { submit, submitting, error } = useSubmit();
  const [summary, setSummary] = useState(project.health_summary || '');
  const [status, setStatus] = useState(project.status);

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
      <textarea rows={2} aria-label="Status summary for the client" value={summary} onChange={(e) => setSummary(e.target.value)} style={{ padding: '6px 8px', fontSize: '12.5px' }} />
      <FormError message={error} />
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '6px' }}>
        <button type="button" className="btn-secondary" onClick={onDone}>Cancel</button>
        <button type="button" className="btn-primary" disabled={submitting} onClick={save}><Save size={12} /> {submitting ? 'Saving...' : 'Save'}</button>
      </div>
    </div>
  );
};
