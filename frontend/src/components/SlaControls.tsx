import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertOctagon, ArrowRight, Clock } from 'lucide-react';
import { apiFetch, ProjectItem } from '../lib/api';
import { useOptions } from '../lib/options';
import { refreshTicketData } from '../lib/refresh';
import { bestUnit, formatMinutes, formatSeconds, SLA_UNITS, SlaTimers, SlaUnit, TicketSla, useLiveNow } from '../lib/sla';
import { useSubmit } from '../lib/useSubmit';
import { FormModal } from './Modal';

/** Time left or overdue. Counts by itself, so a list does not redraw every second. */
export const SlaBadge: React.FC<{ sla?: TicketSla | null; isClosed: boolean }> = ({ sla, isClosed }) => {
  const now = useLiveNow(Boolean(sla?.enabled) && !isClosed);
  if (!sla?.enabled || !sla.due_at) return null;
  if (isClosed) {
    return <span className={`badge ${sla.is_breached ? 'badge-breached' : 'badge-resolved'}`}>{sla.is_breached ? 'CLOSED LATE' : 'CLOSED IN TIME'}</span>;
  }
  const left = Math.floor((new Date(sla.due_at).getTime() - now) / 1000);
  const Icon = left > 0 ? Clock : AlertOctagon;
  return (
    <span className={`badge ${left > 0 ? 'badge-sla-active' : 'badge-breached'}`} title={`Time limit (SLA): ${formatMinutes(sla.minutes)}`} style={{ whiteSpace: 'nowrap' }}>
      <Icon size={11} /> {left > 0 ? `${formatSeconds(left)} left` : `LATE +${formatSeconds(-left)}`}
    </span>
  );
};

/** Shown on project cards. */
export const BreachedCount: React.FC<{ count: number }> = ({ count }) =>
  count > 0 && <span className="badge badge-breached">{count} LATE</span>;

/** A duration in days, hours or minutes. Changing the unit never changes the duration. */
export const DurationInput: React.FC<{
  label: string;
  minutes: number | null;
  onChange: (minutes: number | null) => void;
  placeholder?: string;
  disabled?: boolean;
}> = ({ label, minutes, onChange, placeholder = 'Not set', disabled }) => {
  const { slaMaxMinutes } = useOptions();
  const [unit, setUnit] = useState(() => bestUnit(minutes));
  const inUnit = (u: SlaUnit) => (minutes ? String(Number((minutes / u.minutes).toFixed(3))) : '');
  const [text, setText] = useState(() => inUnit(unit)); // as typed, so "0." does not turn into something else
  return (
    <div className="sla-timer-group">
      <input
        type="number"
        aria-label={label}
        min={0}
        max={slaMaxMinutes && slaMaxMinutes / unit.minutes}
        step="any"
        disabled={disabled}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          onChange(Math.round(Number(e.target.value) * unit.minutes) || null);
        }}
        placeholder={placeholder}
        className="sla-timer-input"
      />
      <div className="sla-unit-track" role="group" aria-label={`Unit of ${label}`}>
        {SLA_UNITS.map((u) => (
          <button key={u.key} type="button" disabled={disabled} aria-pressed={unit.key === u.key} onClick={() => { setUnit(u); setText(inUnit(u)); }} className={`sla-unit-pill${unit.key === u.key ? ' active' : ''}`}>
            {u.label}
          </button>
        ))}
      </div>
    </div>
  );
};

/** The timers of a project, one per severity. */
export const SlaTimersModal: React.FC<{ project: Pick<ProjectItem, 'id' | 'name' | 'sla_minutes'>; onClose: () => void }> = ({ project, onClose }) => {
  const queryClient = useQueryClient();
  const { choices } = useOptions();
  const { submit, submitting, error } = useSubmit();
  const [timers, setTimers] = useState<Record<string, number | null>>(project.sla_minutes ?? {});

  const save = () =>
    submit(async () => {
      await apiFetch(`/projects/${project.id}`, { method: 'PATCH', body: JSON.stringify({ sla_minutes: timers }) });
      await Promise.all([refreshTicketData(queryClient), queryClient.invalidateQueries({ queryKey: ['ticket-schema', project.id] })]);
      onClose();
    });

  return (
    <FormModal title={`Time Limits (SLA): ${project.name}`} onClose={onClose} onSubmit={save} submitting={submitting} error={error} submitLabel="Save Time Limits">
      <p style={{ color: 'var(--text-subtle)' }}>How long a ticket may stay open. New tickets with a time limit use these times; tickets that already have one do not change.</p>
      {choices('severities').map((s) => (
        <div key={s.value} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '10px', flexWrap: 'wrap' }}>
          <span className={`badge badge-${s.value}`}>{s.label}</span>
          <DurationInput label={`${s.label} time limit`} minutes={timers[s.value] ?? null} onChange={(minutes) => setTimers((prev) => ({ ...prev, [s.value]: minutes }))} />
        </div>
      ))}
    </FormModal>
  );
};

/** The timers of a project as text. */
export const SlaTimerList: React.FC<{ timers: SlaTimers | null }> = ({ timers }) => {
  const { choices } = useOptions();
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '14px', fontSize: '12.5px' }}>
      {choices('severities').map((s) => (
        <span key={s.value} style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
          <span className={`badge badge-${s.value}`}>{s.label}</span> {formatMinutes(timers?.[s.value])}
        </span>
      ))}
    </div>
  );
};

interface SlaAlert {
  id: string;
  ticket_number: string;
  subject: string;
  sla: TicketSla;
}

const SHOWN_ALERTS = 6;

/** Overdue tickets, for staff. Shows nothing when there are none. */
export const SlaAlerts: React.FC<{ projectId?: string; onSelectTicket: (id: string) => void }> = ({ projectId, onSelectTicket }) => {
  const { data } = useQuery({
    queryKey: ['sla-alerts', projectId || 'all'],
    queryFn: () => apiFetch<{ total: number; alerts: SlaAlert[] }>(`/tickets/sla-alerts?limit=${SHOWN_ALERTS}${projectId ? `&project_id=${projectId}` : ''}`),
    refetchInterval: 30_000,
  });
  if (!data?.total) return null;
  return (
    <div className="sla-alert-banner" style={{ marginBottom: '16px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 700, fontSize: '13.5px' }}>
        <AlertOctagon size={16} />
        <span role="status">{data.total === 1 ? '1 open ticket is' : `${data.total} open tickets are`} past the time limit</span>
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
        {data.alerts.map((a) => (
          <button key={a.id} type="button" onClick={() => onSelectTicket(a.id)} className="btn-secondary" style={{ padding: '5px 10px', fontSize: '12px', maxWidth: '100%', flexWrap: 'wrap' }}>
            <span className="font-mono" style={{ fontWeight: 700 }}>#{a.ticket_number}</span>
            <span style={{ maxWidth: '220px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{a.subject}</span>
            <SlaBadge sla={a.sla} isClosed={false} />
            <ArrowRight size={12} />
          </button>
        ))}
        {data.total > data.alerts.length && <span style={{ fontSize: '12px', alignSelf: 'center' }}>and {data.total - data.alerts.length} more</span>}
      </div>
    </div>
  );
};
