import React, { useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Bell } from 'lucide-react';
import { apiFetch, StatusTone } from '../lib/api';
import { useSubmit } from '../lib/useSubmit';
import { FormError, StatusBadge } from './Feedback';

interface Update {
  id: string;
  ticket_number: string;
  subject: string;
  status: { name: string; tone: StatusTone; is_closed: boolean };
  reply: { author_name: string; content: string } | null;
  client_status_note: string | null;
  updated_at: string;
}

/** What changed on the tickets of a client since they last marked the news as read. */
export const ClientUpdates: React.FC<{ onSelectTicket: (id: string) => void }> = ({ onSelectTicket }) => {
  const { submit, submitting, error } = useSubmit();
  // Under "tickets", so it is loaded again whenever a ticket changes
  const query = useQuery({
    queryKey: ['tickets', 'client-updates'],
    queryFn: () => apiFetch<{ data: Update[] }>('/tickets/updates'),
    refetchInterval: 60_000,
  });
  const updates = query.data?.data || [];
  if (updates.length === 0) return null;

  const markRead = () =>
    submit(async () => {
      await apiFetch('/tickets/updates/seen', { method: 'POST' });
      await query.refetch();
    });

  return (
    <div className="ops-card" style={{ marginBottom: '20px', borderColor: 'var(--primary)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', marginBottom: '8px' }}>
        <h2 style={{ fontSize: '14px', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '7px' }}>
          <Bell size={15} color="var(--primary)" /> What changed since your last visit ({updates.length})
        </h2>
        <button type="button" className="btn-secondary" disabled={submitting} onClick={markRead} style={{ padding: '3px 9px', fontSize: '11.5px' }}>Mark all as read</button>
      </div>
      <FormError message={error} />
      <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
        {updates.map((u) => (
          <button key={u.id} type="button" className="btn-secondary" onClick={() => onSelectTicket(u.id)} style={{ justifyContent: 'flex-start', flexWrap: 'wrap', textAlign: 'left', whiteSpace: 'normal' }}>
            <span className="font-mono" style={{ fontSize: '11.5px', color: 'var(--primary)' }}>#{u.ticket_number}</span>
            <strong>{u.subject}</strong>
            <StatusBadge status={u.status} />
            <span style={{ flexBasis: '100%', fontSize: '12px', color: 'var(--text-muted)' }}>
              {u.reply ? `${u.reply.author_name} replied: ${u.reply.content.slice(0, 140)}` : u.client_status_note ? `Update: ${u.client_status_note.slice(0, 140)}` : `The status is now ${u.status.name}`}
              {' · '}{new Date(u.updated_at).toLocaleString()}
            </span>
          </button>
        ))}
      </div>
    </div>
  );
};

interface StaffUpdate extends Pick<Update, 'id' | 'ticket_number' | 'subject' | 'status' | 'updated_at'> {
  text: string;
}

/** Bell for staff: what others changed on the tickets they own or raised, and late tickets of their teams. */
export const StaffUpdates: React.FC<{ onSelectTicket: (id: string) => void }> = ({ onSelectTicket }) => {
  const [open, setOpen] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const { submit, submitting, error } = useSubmit();
  const query = useQuery({
    queryKey: ['tickets', 'staff-updates'],
    queryFn: () => apiFetch<{ data: StaffUpdate[] }>('/tickets/updates'),
    refetchInterval: 60_000,
  });
  const updates = query.data?.data || [];

  const markRead = () => {
    panel.current?.focus(); // the button goes away, and losing the focus would close the menu
    return submit(async () => {
      await apiFetch('/tickets/updates/seen', { method: 'POST' });
      await query.refetch();
    });
  };

  return (
    <div
      onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false); }}
      onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false); }}
    >
      <button type="button" className="btn-secondary" aria-expanded={open} aria-label={`News (${updates.length})`} title="News about your tickets" onClick={() => setOpen((o) => !o)}>
        <Bell size={14} />
        {updates.length > 0 && <span className="badge badge-breached" style={{ padding: '0 6px', fontSize: '10.5px' }}>{updates.length}</span>}
      </button>
      {open && (
        <div ref={panel} className="ops-card" tabIndex={-1} style={{ position: 'absolute', top: '100%', right: '14px', width: 'min(360px, calc(100vw - 28px))', maxHeight: '70vh', overflowY: 'auto', padding: '12px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px' }}>
            <strong style={{ fontSize: '13px' }}>News about your tickets</strong>
            {updates.length > 0 && <button type="button" className="btn-secondary" disabled={submitting} onClick={markRead} style={{ padding: '3px 9px', fontSize: '11.5px' }}>Mark all as read</button>}
          </div>
          <FormError message={error || query.error?.message} />
          {updates.length === 0 && !query.error && <span style={{ fontSize: '12.5px', color: 'var(--text-subtle)' }}>{query.isLoading ? 'Loading...' : 'Nothing new.'}</span>}
          {updates.map((u) => (
            <button key={u.id} type="button" className="btn-secondary" onClick={() => { setOpen(false); onSelectTicket(u.id); }} style={{ justifyContent: 'flex-start', flexWrap: 'wrap', textAlign: 'left', whiteSpace: 'normal' }}>
              <strong>{u.subject}</strong>
              <StatusBadge status={u.status} />
              <span style={{ flexBasis: '100%', fontSize: '12px', color: 'var(--text-muted)' }}>{u.text} · {new Date(u.updated_at).toLocaleString()}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
