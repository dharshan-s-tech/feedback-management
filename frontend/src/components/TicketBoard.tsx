import React, { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { apiFetch, TicketRow, WorkflowStatusItem } from '../lib/api';
import { useConfirm } from '../lib/confirm';
import { useOptions } from '../lib/options';
import { refreshTicketData } from '../lib/refresh';
import { useSubmit } from '../lib/useSubmit';
import { FormError, StatusBadge } from './Feedback';
import { SlaBadge } from './SlaControls';
import { TicketPreview } from './TicketPreview';

type Column = Pick<WorkflowStatusItem, 'id' | 'name' | 'tone' | 'is_closed'> & Partial<WorkflowStatusItem>;

/** The tickets of the list as cards, one column per status. Dropping a card elsewhere changes its status. */
export const TicketBoard: React.FC<{
  tickets: TicketRow[];
  statuses: WorkflowStatusItem[];
  canMove: boolean;
  onSelectTicket: (id: string) => void;
}> = ({ tickets, statuses, canMove, onSelectTicket }) => {
  const queryClient = useQueryClient();
  const confirm = useConfirm();
  const { labelOf } = useOptions();
  const { submit, submitting, error, setError } = useSubmit();
  const [dragged, setDragged] = useState<TicketRow | null>(null);
  const [overId, setOverId] = useState('');

  // Statuses of a single project or archived ones are only known from the tickets themselves
  const others = new Map(tickets.filter((t) => !statuses.some((s) => s.id === t.status.id)).map((t) => [t.status.id, t.status]));
  const columns: Column[] = [...statuses, ...others.values()];

  const move = async (ticket: TicketRow, target: Column) => {
    if (ticket.status.id === target.id) return;
    setError('');
    let remarks: string | undefined;
    if (target.requires_remarks && !ticket.remarks) {
      const answer = await confirm({ title: `Move to ${target.name}`, text: 'This status needs a remark for the team.', ask: 'Internal remarks *', confirmLabel: 'Move' });
      if (!answer) return;
      remarks = answer;
    }
    await submit(async () => {
      await apiFetch(`/tickets/${ticket.id}`, { method: 'PATCH', body: JSON.stringify({ status_id: target.id, remarks }) });
      await refreshTicketData(queryClient);
    });
  };

  return (
    <div>
      <FormError message={error} />
      <div style={{ display: 'flex', gap: '12px', alignItems: 'flex-start', overflowX: 'auto', paddingBottom: '8px' }}>
        {columns.map((column) => {
          const cards = tickets.filter((t) => t.status.id === column.id);
          return (
            <section
              key={column.id}
              aria-label={column.name}
              className="ops-card"
              onDragOver={(e) => { if (dragged) { e.preventDefault(); setOverId(column.id); } }}
              onDrop={(e) => { e.preventDefault(); setOverId(''); if (dragged) void move(dragged, column); setDragged(null); }}
              style={{ flex: '0 0 230px', minHeight: '140px', padding: '10px', display: 'flex', flexDirection: 'column', gap: '8px', backgroundColor: 'var(--bg-card-subtle)', borderColor: overId === column.id ? 'var(--primary)' : undefined }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '12px', color: 'var(--text-subtle)' }}>
                <StatusBadge status={column} /> {cards.length}
              </div>
              {cards.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  className="btn-secondary"
                  draggable={canMove && !submitting}
                  onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', t.ticket_number); setDragged(t); }}
                  onDragEnd={() => { setDragged(null); setOverId(''); }}
                  onClick={() => onSelectTicket(t.id)}
                  style={{ flexDirection: 'column', alignItems: 'flex-start', gap: '5px', textAlign: 'left', whiteSpace: 'normal', overflowWrap: 'anywhere' }}
                >
                  <span className="font-mono" style={{ fontSize: '11px', color: 'var(--primary)' }}>#{t.ticket_number}</span>
                  <TicketPreview ticket={t}><strong style={{ fontSize: '12.5px' }}>{t.subject}</strong></TicketPreview>
                  <span style={{ display: 'flex', gap: '5px', flexWrap: 'wrap' }}>
                    <span className={`badge badge-${t.severity}`}>{labelOf('severities', t.severity)}</span>
                    {t.is_blocked && <span className="badge badge-critical">BLOCKED</span>}
                    {t.reopened_by_client && <span className="badge badge-high">Reopened by client</span>}
                    <SlaBadge sla={t.sla} isClosed={t.status.is_closed} />
                  </span>
                  <span style={{ fontSize: '11.5px', color: 'var(--text-subtle)' }}>{t.action_owner?.name || 'Unassigned'}</span>
                </button>
              ))}
            </section>
          );
        })}
      </div>
      {canMove && <small style={{ color: 'var(--text-subtle)' }}>Drag a card to another column to change its status.</small>}
    </div>
  );
};
