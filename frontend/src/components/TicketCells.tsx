import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, ChevronDown, Copy } from 'lucide-react';
import { apiFetch, TicketRow, TicketSchema } from '../lib/api';
import { useConfirm } from '../lib/confirm';
import { personLabel } from '../lib/people';
import { refreshTicketData } from '../lib/refresh';
import { dayLabel, statusLabel } from '../lib/text';
import { StatusBadge } from './Feedback';
import { MenuItem, Popover } from './Popover';

const SOON_DAYS = 3;

const daysUntil = (day: string) => Math.round((new Date(`${day}T00:00`).getTime() - new Date().setHours(0, 0, 0, 0)) / 86_400_000);

/** The deadline as the time that is left. The date itself is in the tooltip. */
export const DeadlineBadge: React.FC<{ day?: string | null; isClosed: boolean }> = ({ day, isClosed }) => {
  if (!day || isClosed) return <>{dayLabel(day)}</>;
  const days = daysUntil(day);
  if (days > SOON_DAYS) return <>{dayLabel(day)}</>;
  return (
    <span className={`badge ${days < 0 ? 'badge-critical' : 'badge-high'}`} title={`Deadline: ${dayLabel(day)}`}>
      {days < 0 ? `Overdue ${-days}d` : days === 0 ? 'Due today' : `${days}d left`}
    </span>
  );
};

/** Copies the ticket number. Browsers allow that only on https and localhost, elsewhere there is no button. */
export const CopyNumber: React.FC<{ number: string }> = ({ number }) => {
  const [copied, setCopied] = useState(false);
  if (!navigator.clipboard) return null;
  return (
    <button
      type="button"
      className="icon-button"
      aria-label={copied ? 'Copied' : `Copy ${number}`}
      title={copied ? 'Copied' : 'Copy ticket number'}
      onClick={async (e) => {
        e.stopPropagation();
        await navigator.clipboard.writeText(number);
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      }}
    >
      {copied ? <Check size={12} /> : <Copy size={12} />}
    </button>
  );
};

interface QuickEditProps {
  ticket: TicketRow;
  field: 'status' | 'owner';
  onError: (message: string) => void;
}

/** Changes the status or the person of a ticket in the list. What is possible is decided by the project. */
export const QuickEdit: React.FC<QuickEditProps> = ({ ticket, field, onError }) => (
  <Popover
    label={`${field === 'status' ? 'Change status' : 'Change person'} of ${ticket.ticket_number}`}
    className="cell-button"
    trigger={
      <>
        {field === 'status' ? <StatusBadge status={ticket.status} /> : <span className="one-line cell-short" title={ticket.action_owner?.name}>{ticket.action_owner?.name || 'Unassigned'}</span>}
        <ChevronDown size={12} />
      </>
    }
  >
    {(close) => <Choices ticket={ticket} field={field} onError={onError} close={close} />}
  </Popover>
);

const Choices: React.FC<QuickEditProps & { close: () => void }> = ({ ticket, field, onError, close }) => {
  const queryClient = useQueryClient();
  const confirm = useConfirm();
  const { data: schema, error } = useQuery({
    queryKey: ['ticket-schema', ticket.project.id],
    queryFn: () => apiFetch<TicketSchema>(`/projects/${ticket.project.id}/ticket-schema`),
  });
  if (!schema) return <p className="menu-note">{error?.message ?? 'Loading...'}</p>;

  const save = async (changes: Record<string, string | null>) => {
    onError('');
    try {
      await apiFetch(`/tickets/${ticket.id}`, { method: 'PATCH', body: JSON.stringify(changes) });
      await refreshTicketData(queryClient);
    } catch (err) {
      onError(`#${ticket.ticket_number}: ${err instanceof Error ? err.message : 'The ticket could not be saved'}`);
    }
  };

  if (field === 'status') {
    if (!schema.editable_fields.includes('status_id')) return <p className="menu-note">You cannot change the status here.</p>;
    return schema.statuses.map((s) => (
      <MenuItem
        key={s.id}
        active={s.id === ticket.status.id}
        onClick={async () => {
          close();
          if (s.id === ticket.status.id) return;
          let remarks: string | false | undefined;
          if (s.requires_remarks && !ticket.remarks) {
            remarks = await confirm({ title: `Change to ${s.name}`, text: 'This status needs a remark for the team.', ask: 'Internal remarks *', confirmLabel: 'Save' });
            if (!remarks) return;
          }
          await save({ status_id: s.id, ...(remarks && { remarks }) });
        }}
      >
        {statusLabel(s, schema.statuses)}
      </MenuItem>
    ));
  }

  const people = schema.assignable_users;
  if (people.length === 0) return <p className="menu-note">You cannot assign this ticket.</p>;
  const assign = (id: string | null) => {
    close();
    if (id !== (ticket.action_owner?.id ?? null)) void save({ action_owner_id: id });
  };
  return (
    <>
      {(!ticket.action_owner || schema.capabilities.can_unassign) && <MenuItem active={!ticket.action_owner} onClick={() => assign(null)}>Unassigned</MenuItem>}
      {people.map((u) => <MenuItem key={u.id} active={u.id === ticket.action_owner?.id} onClick={() => assign(u.id)}>{personLabel(u, u.role)}</MenuItem>)}
    </>
  );
};
