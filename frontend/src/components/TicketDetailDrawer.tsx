import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { X, Send, Paperclip, CheckCircle2, MessageSquareWarning, RotateCcw, ShieldAlert, Save, Trash2, Calendar } from 'lucide-react';
import { apiFetch, QuickReply, TicketRow, WorkflowStatusItem } from '../lib/api';
import { useOptions } from '../lib/options';
import { personLabel } from '../lib/people';
import { refreshTicketData } from '../lib/refresh';
import { useAuth } from '../context/AuthContext';
import { statusLabel } from '../lib/text';
import { closeOnBackdrop, useDialog } from '../lib/useDialog';
import { AdvancedOptions, CheckField, Field } from './Modal';
import { formatMinutes, SlaTimers } from '../lib/sla';
import { AttachmentItem } from './AttachmentItem';
import { Question, useConfirm, useGuardedClose } from '../lib/confirm';
import { FormError, StatusBadge } from './Feedback';
import { DurationInput, SlaBadge } from './SlaControls';

interface TicketSchema {
  editable_fields: string[];
  capabilities: { can_set_sla: boolean; has_client: boolean; can_ask_client: boolean; can_unassign: boolean };
  comment_visibilities: string[];
  sla_minutes: SlaTimers | null;
  modules: Array<{ id: string; name: string }>;
  categories: Array<{ id: string; name: string }>;
  statuses: WorkflowStatusItem[];
  severities: string[];
  assignable_users: Array<{ id: string; name: string; username?: string | null; email: string; role: string }>;
}

const triageOf = (ticket: TicketRow) => ({
  status_id: ticket.status.id,
  module_id: ticket.module?.id ?? '',
  category_id: ticket.category?.id ?? '',
  severity: ticket.severity as string,
  action_owner_id: ticket.action_owner?.id ?? '',
  deadline_date: ticket.deadline_date ?? '',
  bs_translated_brief: ticket.bs_translated_brief ?? '',
  remarks: ticket.remarks ?? '',
  client_status_note: ticket.client_status_note ?? '',
  is_client_visible: ticket.is_client_visible,
  is_blocked: ticket.is_blocked,
  blocker_reason: ticket.blocker_reason ?? '',
  sla_enabled: Boolean(ticket.sla?.enabled),
  sla_minutes: ticket.sla?.minutes ?? null,
});
type Triage = ReturnType<typeof triageOf>;

const CLEARABLE = ['module_id', 'category_id', 'action_owner_id', 'deadline_date'];

interface TicketDetailDrawerProps {
  ticketId: string;
  onClose: () => void;
  onChanged?: () => void;
}

export const TicketDetailDrawer: React.FC<TicketDetailDrawerProps> = ({
  ticketId,
  onClose,
  onChanged,
}) => {
  const { user, hasPermission } = useAuth();
  const confirm = useConfirm();
  const queryClient = useQueryClient();
  const isClient = user?.role.dashboard_archetype === 'client';

  const { data: detailRes, error: loadError } = useQuery({
    queryKey: ['ticket-detail', ticketId],
    queryFn: () => apiFetch<{ ticket: TicketRow }>(`/tickets/${ticketId}`),
  });
  const ticket = detailRes?.ticket;

  const schemaQuery = useQuery({
    queryKey: ['ticket-schema', ticket?.project.id],
    queryFn: () => apiFetch<TicketSchema>(`/projects/${ticket!.project.id}/ticket-schema`),
    enabled: Boolean(ticket) && !isClient,
  });
  const schema = schemaQuery.data;
  const { choices, labelOf } = useOptions();
  const quickRepliesQuery = useQuery({
    queryKey: ['quick-replies'],
    queryFn: () => apiFetch<{ data: QuickReply[] }>('/quick-replies'),
    enabled: !isClient && hasPermission('ticket:publish_client_update'),
  });
  const quickReplies = quickRepliesQuery.data?.data || [];

  // Only the changes; everything else follows the ticket when it is reloaded
  const [edits, setEdits] = useState<Partial<Triage>>({});
  const hasEdits = Boolean(ticket) && Object.entries(edits).some(([key, value]) => value !== triageOf(ticket!)[key as keyof Triage]);
  const set = (patch: Partial<Triage>) => setEdits((prev) => ({ ...prev, ...patch }));
  const [commentText, setCommentText] = useState('');
  const guardedClose = useGuardedClose(onClose);
  const close = () => void guardedClose(hasEdits || Boolean(commentText.trim()));
  const modalRef = useDialog(close);
  // Staff can have other permissions in a project than elsewhere, so the project decides
  const canCommentClient = isClient ? hasPermission('ticket:comment_client') : Boolean(schema?.comment_visibilities.includes('client_public'));
  // Projects of the internal team have no client, so nothing about clients is offered there
  const hasClient = isClient || Boolean(schema?.capabilities.has_client);
  const allowed = choices('comment_visibilities').filter((c) => schema?.comment_visibilities.includes(c.value));
  const staffOnly = allowed.filter((c) => c.value !== 'client_public');
  const visibilities = hasClient || staffOnly.length === 0 ? allowed : staffOnly;
  const [chosenVisibility, setCommentVisibility] = useState('');
  const commentVisibility = [chosenVisibility, 'client_public', 'dev_internal'].find((v) => visibilities.some((c) => c.value === v)) ?? '';
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [commenting, setCommenting] = useState(false);
  const [uploading, setUploading] = useState(false);

  const reload = async () => {
    await refreshTicketData(queryClient);
    onChanged?.();
  };

  const handleSaveTriage = async () => {
    if (!ticket) return;
    setError('');
    setSaving(true);
    try {
      const original = triageOf(ticket);
      const changes = Object.entries(edits)
        .filter(([key, value]) => value !== original[key as keyof Triage])
        .map(([key, value]) => [key, value === '' && CLEARABLE.includes(key) ? null : value]);
      if (changes.length > 0) {
        await apiFetch(`/tickets/${ticket.id}`, { method: 'PATCH', body: JSON.stringify(Object.fromEntries(changes)) });
        await reload();
      }
      // Keeps what was typed while the save was running
      setEdits((now) => Object.fromEntries(Object.entries(now).filter(([key, value]) => value !== edits[key as keyof Triage])));
    } catch (err: any) {
      setError(err.message || 'The ticket could not be saved');
    } finally {
      setSaving(false);
    }
  };

  const handlePostComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ticket || commenting || !commentText.trim()) return;
    setError('');
    setCommenting(true);
    try {
      await apiFetch(`/tickets/${ticket.id}/comments`, {
        method: 'POST',
        body: JSON.stringify({
          content: commentText,
          visibility: isClient ? 'client_public' : commentVisibility,
        }),
      });
      setCommentText((now) => (now === commentText ? '' : now)); // keeps a comment started meanwhile
      await reload();
    } catch (err: any) {
      setError(err.message || 'The comment could not be sent');
    } finally {
      setCommenting(false);
    }
  };

  const handleDeleteComment = async (commentId: string) => {
    if (!ticket || !(await confirm({ title: 'Delete comment', text: 'This comment will be removed for everyone.', confirmLabel: 'Delete' }))) return;
    setError('');
    try {
      await apiFetch(`/tickets/${ticket.id}/comments/${commentId}`, { method: 'DELETE' });
      await reload();
    } catch (err: any) {
      setError(err.message || 'The comment could not be deleted');
    }
  };

  const handleUploadEvidence = async (file: File) => {
    if (!ticket) return;
    setError('');
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append('ticket_id', ticket.id);
      fd.append('file', file);
      await apiFetch('/evidence/upload', { method: 'POST', body: fd });
      await reload();
    } catch (err: any) {
      setError(err.message || 'The file could not be uploaded');
    } finally {
      setUploading(false);
    }
  };

  const handleSoftDelete = async () => {
    if (!ticket || !(await confirm({ title: `Delete ticket #${ticket.ticket_number}`, text: 'It disappears from all lists. You can restore it from the activity log.', confirmLabel: 'Delete' }))) return;
    try {
      await apiFetch(`/tickets/${ticket.id}`, { method: 'DELETE' });
      onClose();
      await refreshTicketData(queryClient);
    } catch (err: any) {
      setError(err.message || 'The ticket could not be deleted');
    }
  };

  // The two shortcuts at the top: ask for the reason, then save only that
  const askAndSend = async (question: Question, path: string, method: string, bodyOf: (text: string) => object) => {
    const text = await confirm(question);
    if (!text) return;
    setError('');
    try {
      await apiFetch(`/tickets/${ticketId}${path}`, { method, body: JSON.stringify(bodyOf(text)) });
      await reload();
    } catch (err: any) {
      setError(err.message || 'The ticket could not be saved');
    }
  };

  const handleReopen = () =>
    askAndSend(
      { title: 'Reopen ticket', text: 'Tell us what is still wrong. Your text is added as a comment.', ask: 'Reason *', confirmLabel: 'Reopen' },
      '/reopen',
      'POST',
      (reason) => ({ reason })
    );

  const handleBlock = () =>
    askAndSend(
      { title: 'Blocked / needs info', text: 'Support and the team lead see that this ticket cannot continue. The client does not.', ask: 'What is missing or blocking it? *', confirmLabel: 'Flag as Blocked' },
      '',
      'PATCH',
      (blocker_reason) => ({ is_blocked: true, blocker_reason })
    );

  const handleAskClient = () =>
    askAndSend(
      { title: 'Ask the client', text: 'The client sees your question, and the ticket waits for the answer. Use plain language.', ask: 'Question *', confirmLabel: 'Send Question' },
      '/ask-client',
      'POST',
      (question) => ({ question })
    );

  const handleConfirm = async () => {
    if (!(await confirm({ title: 'Is everything solved?', text: 'The ticket is then finished. If something is still wrong, use Reopen instead.', confirmLabel: 'Yes, it is solved' }))) return;
    setError('');
    try {
      await apiFetch(`/tickets/${ticketId}/confirm`, { method: 'POST' });
      await reload();
    } catch (err: any) {
      setError(err.message || 'The ticket could not be saved');
    }
  };

  const triage = ticket && { ...triageOf(ticket), ...edits };
  const nextStatus = schema?.statuses.find((s) => s.id === triage?.status_id);
  const can = (field: string) => Boolean(schema?.editable_fields.includes(field));
  const canAssign = Boolean(schema?.assignable_users.length);
  const canSetSla = Boolean(schema?.capabilities.can_set_sla) && !ticket?.status.is_closed;
  const canSave = canAssign || canSetSla || Boolean(schema?.editable_fields.length);
  // The stored choice stays visible even if it can no longer be picked, e.g. an archived module
  const stored = (current: { id: string; name: string } | null, options: Array<{ id: string }>) =>
    current && !options.some((o) => o.id === current.id) ? <option value={current.id}>{current.name}</option> : null;

  return (
    <div className="modal-overlay" onMouseDown={closeOnBackdrop(close)}>
      <div
        ref={modalRef}
        role="dialog"
        tabIndex={-1}
        aria-modal="true"
        aria-label={ticket?.subject ?? 'Ticket'}
        className="modal-content ticket-drawer"
        style={{ maxWidth: '1040px', maxHeight: '92vh' }}
      >
        {!ticket ? (
          <div style={{ padding: '40px', textAlign: 'center', color: 'var(--text-subtle)' }}>
            {loadError ? (
              <>
                <p role="alert" style={{ marginBottom: '12px' }}>{loadError.message}</p>
                <button type="button" onClick={onClose} className="btn-secondary">Close</button>
              </>
            ) : (
              'Loading ticket...'
            )}
          </div>
        ) : (
          <>
            {/* Header */}
            <div
              style={{
                padding: '18px 24px',
                borderBottom: '1px solid var(--border-subtle)',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'flex-start',
                flexWrap: 'wrap',
                gap: '16px',
              }}
            >
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px', flexWrap: 'wrap' }}>
                  <span className="font-mono" style={{ fontSize: '12px', fontWeight: 700, color: 'var(--primary)' }}>
                    #{ticket.ticket_number}{isClient ? '' : ` · No. ${ticket.serial_no}`}
                  </span>
                  <span className="badge badge-progress">{ticket.project.name}</span>
                  <span className={`badge badge-${ticket.severity}`}>{labelOf('severities', ticket.severity)}</span>
                  <StatusBadge status={ticket.status} />
                  {ticket.is_blocked && !isClient && (
                    <span className="badge badge-critical">BLOCKED</span>
                  )}
                  {ticket.reopened_by_client && <span className="badge badge-high">Reopened by client</span>}
                  <SlaBadge sla={ticket.sla} isClosed={ticket.status.is_closed} />
                </div>
                <h2 style={{ fontSize: '17px', fontWeight: 700 }}>{ticket.subject}</h2>
                <div style={{ fontSize: '12px', color: 'var(--text-subtle)', marginTop: '2px' }}>
                  Raised by {ticket.raised_by_name}
                  {isClient
                    ? ` on ${new Date(ticket.created_at).toLocaleDateString()}`
                    : ` via ${ticket.source_label} · ${ticket.status.is_closed ? 'Was open for' : 'Open for'} ${Math.floor(ticket.aging_minutes / 60)}h ${ticket.aging_minutes % 60}m`}
                </div>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
                {ticket.can_confirm && canCommentClient && (
                  <button type="button" onClick={handleConfirm} className="btn-primary"><CheckCircle2 size={13} /> Confirm Solved</button>
                )}
                {ticket.status.is_closed && canCommentClient && (
                  <button type="button" onClick={handleReopen} className="btn-secondary"><RotateCcw size={13} /> Reopen</button>
                )}
                {!ticket.status.is_closed && ticket.is_client_visible && schema?.capabilities.can_ask_client && (
                  <button type="button" onClick={handleAskClient} className="btn-secondary"><MessageSquareWarning size={13} /> Ask Client</button>
                )}
                {!ticket.status.is_closed && !ticket.is_blocked && can('is_blocked') && (
                  <button type="button" onClick={handleBlock} className="btn-secondary"><ShieldAlert size={13} /> Blocked / Needs Info</button>
                )}
                {!isClient && hasPermission('ticket:delete') && (
                  <button type="button" onClick={handleSoftDelete} className="btn-danger" title="Deleted tickets can be restored from the activity log">
                    <Trash2 size={13} />
                    <span>Delete</span>
                  </button>
                )}
                <button type="button" onClick={close} className="btn-secondary">
                  <X size={14} /> Close
                </button>
              </div>
            </div>

            {error && (
              <div role="alert" style={{ margin: '12px 24px 0', padding: '10px 12px', borderRadius: '6px', backgroundColor: 'var(--urgent-bg)', color: 'var(--urgent-text)', fontSize: '12.5px' }}>
                {error}
              </div>
            )}

            {/* What people change most, always in view */}
            {!isClient && schema && triage && (
              <div className="ops-form-grid" style={{ padding: '12px 24px', borderBottom: '1px solid var(--border-subtle)', flexShrink: 0, backgroundColor: 'var(--bg-card-subtle)', alignItems: 'end', fontSize: '12.5px' }}>
                <Field label="Status">
                  <select disabled={!can('status_id')} value={triage.status_id} onChange={(e) => set({ status_id: e.target.value })}>
                    {stored(ticket.status, schema.statuses)}
                    {schema.statuses.map((s) => {
                      const needs = [s.requires_remarks && 'remarks', s.requires_deadline && 'deadline'].filter(Boolean).join(' + ');
                      return <option key={s.id} value={s.id}>{statusLabel(s, schema.statuses)}{needs ? ` (needs ${needs})` : ''}</option>;
                    })}
                  </select>
                </Field>
                <Field label="Action owner">
                  <select disabled={!canAssign} value={triage.action_owner_id} onChange={(e) => set({ action_owner_id: e.target.value })}>
                    <option value="" disabled={Boolean(ticket.action_owner) && !schema.capabilities.can_unassign}>Unassigned</option>
                    {stored(ticket.action_owner, schema.assignable_users)}
                    {schema.assignable_users.map((u) => <option key={u.id} value={u.id}>{personLabel(u, u.role)}</option>)}
                  </select>
                </Field>
                <Field label={`Deadline${nextStatus?.requires_deadline ? ' * (required)' : ''}`}>
                  <input type="date" disabled={!can('deadline_date')} value={triage.deadline_date} onChange={(e) => set({ deadline_date: e.target.value })} />
                </Field>
                {canSave && (
                  <button type="button" onClick={handleSaveTriage} disabled={saving} className="btn-primary" style={{ justifyContent: 'center', height: '36px' }}>
                    <Save size={14} />
                    <span>{saving ? 'Saving...' : 'Save Changes'}</span>
                  </button>
                )}
              </div>
            )}

            {/* Body Split */}
            <div style={{ display: 'grid', gridTemplateColumns: isClient ? '1fr' : '1.35fr 1fr', overflowY: 'auto', flex: 1 }}>
              {/* Left: Descriptions, Translation & Thread */}
              <div style={{ padding: '20px 24px', borderRight: isClient ? 'none' : '1px solid var(--border-subtle)', display: 'flex', flexDirection: 'column', gap: '16px' }}>
                <div className="ops-card" style={{ backgroundColor: 'var(--bg-card-subtle)', padding: '14px' }}>
                  <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-subtle)', marginBottom: '6px' }}>
                    {isClient ? 'Feedback' : 'Original Request'}
                  </div>
                  <div style={{ fontSize: '13.5px', whiteSpace: 'pre-wrap' }}>{ticket.original_description}</div>
                  {Object.entries(ticket.custom_fields ?? {}).map(([label, value]) => (
                    <div key={label} style={{ marginTop: '10px', paddingTop: '8px', borderTop: '1px solid var(--border-subtle)', fontSize: '12.5px' }}>
                      <strong style={{ color: 'var(--primary)', textTransform: 'capitalize' }}>{label.replaceAll('_', ' ')}:</strong> <span>{String(value)}</span>
                    </div>
                  ))}
                </div>

                {!isClient && ticket.bs_translated_brief && (
                  <div className="ops-card" style={{ borderColor: 'var(--primary)', padding: '14px' }}>
                    <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--primary)', marginBottom: '6px' }}>
                      Team Summary
                    </div>
                    <div style={{ fontSize: '13.5px', whiteSpace: 'pre-wrap' }}>{ticket.bs_translated_brief}</div>
                  </div>
                )}

                {ticket.client_status_note && (
                  <div className="ops-card" style={{ borderColor: 'var(--resolved-dot)', padding: '14px' }}>
                    <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--resolved-text)', marginBottom: '6px' }}>
                      {isClient ? 'Latest Update' : 'Client Status Update'}
                    </div>
                    <div style={{ fontSize: '13.5px' }}>{ticket.client_status_note}</div>
                  </div>
                )}

                {/* Attachments */}
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                    <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-subtle)' }}>
                      Attachments ({ticket.attachments.length})
                    </span>
                    <label className="btn-secondary" style={{ padding: '4px 10px', fontSize: '11.5px', cursor: 'pointer' }}>
                      <Paperclip size={13} />
                      <span>{uploading ? 'Uploading...' : 'Upload File'}</span>
                      <input
                        type="file"
                        className="visually-hidden"
                        disabled={uploading}
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          e.target.value = ''; // so the same file can be picked again
                          if (file) handleUploadEvidence(file);
                        }}
                      />
                    </label>
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                    {ticket.attachments.map((att) => <AttachmentItem key={att.id} attachment={att} showVerdict={!isClient} onError={setError} />)}
                  </div>
                </div>

                {/* Conversation Thread */}
                <div>
                  <div style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-subtle)', marginBottom: '10px' }}>
                    {isClient ? 'Messages' : 'Discussion'} ({ticket.comments?.length || 0})
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginBottom: '14px' }}>
                    {(ticket.comments || []).map((c) => (
                      <div
                        key={c.id}
                        style={{
                          padding: '10px 12px',
                          borderRadius: '8px',
                          border: '1px solid var(--border-subtle)',
                          backgroundColor:
                            c.visibility === 'client_public'
                              ? 'var(--bg-card-subtle)'
                              : 'rgba(245, 158, 11, 0.1)',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11.5px', marginBottom: '4px' }}>
                          <strong>
                            {c.author_name} · <span style={{ color: 'var(--text-subtle)', fontWeight: 500 }}>{c.author_role_label}</span>
                          </strong>
                          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                            {!isClient && <span className="badge badge-medium" style={{ fontSize: '10px' }}>{c.visibility_label}</span>}
                            {c.can_delete && (
                              <button type="button" onClick={() => handleDeleteComment(c.id)} aria-label={`Delete comment by ${c.author_name}`} title="Delete comment" style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--urgent-text)', padding: '2px' }}>
                                <Trash2 size={12} />
                              </button>
                            )}
                          </span>
                        </div>
                        <div style={{ fontSize: '13px', whiteSpace: 'pre-wrap' }}>{c.content}</div>
                      </div>
                    ))}
                  </div>

                  {(isClient ? canCommentClient : visibilities.length > 0) && (
                    <form onSubmit={handlePostComment} style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                      {!isClient && (
                        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                          {visibilities.map((c) => (
                            <button
                              key={c.value}
                              type="button"
                              aria-pressed={commentVisibility === c.value}
                              onClick={() => setCommentVisibility(c.value)}
                              className={commentVisibility === c.value ? 'btn-primary' : 'btn-secondary'}
                              style={{ padding: '4px 10px', fontSize: '11.5px' }}
                            >
                              {c.label}
                            </button>
                          ))}
                        </div>
                      )}
                      {!isClient && hasClient && (
                        <small style={{ color: 'var(--text-subtle)' }}>
                          {commentVisibility === 'client_public' ? 'The client will see this comment.' : 'Hidden from the client.'}
                        </small>
                      )}
                      <div style={{ display: 'flex', gap: '8px' }}>
                        <input
                          type="text"
                          aria-label="Comment"
                          value={commentText}
                          onChange={(e) => setCommentText(e.target.value)}
                          placeholder={isClient ? 'Write a message to the support team' : 'Add a comment'}
                          style={{ flex: 1, height: '36px', padding: '0 12px', fontSize: '13px' }}
                        />
                        <button type="submit" disabled={commenting || !commentText.trim()} className="btn-primary">
                          <Send size={13} />
                          <span>{commenting ? 'Sending...' : 'Send'}</span>
                        </button>
                      </div>
                    </form>
                  )}
                </div>
              </div>

              {/* Right: Triage, Translation, Status & Routing Controls (Internal Only) */}
              {!isClient && (!schema || !triage) && (
                <div style={{ padding: '20px 22px', fontSize: '12.5px', color: 'var(--text-subtle)' }}>
                  {schemaQuery.error ? <FormError message={schemaQuery.error.message} /> : 'Loading ticket settings...'}
                </div>
              )}
              {!isClient && schema && triage && (
                <div style={{ padding: '20px 22px', display: 'flex', flexDirection: 'column', gap: '12px', fontSize: '12.5px' }}>
                  <div style={{ fontSize: '12px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-subtle)' }}>Ticket Details</div>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
                    <Field label="Severity">
                      <select disabled={!can('severity')} value={triage.severity} onChange={(e) => set({ severity: e.target.value })}>
                        {schema.severities.map((sv) => <option key={sv} value={sv}>{labelOf('severities', sv)}</option>)}
                      </select>
                    </Field>
                    <Field label="Module">
                      <select disabled={!can('module_id')} value={triage.module_id} onChange={(e) => set({ module_id: e.target.value })}>
                        <option value="">None</option>
                        {stored(ticket.module, schema.modules)}
                        {schema.modules.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                      </select>
                    </Field>
                    <Field label="Category">
                      <select disabled={!can('category_id')} value={triage.category_id} onChange={(e) => set({ category_id: e.target.value })}>
                        <option value="">None</option>
                        {stored(ticket.category, schema.categories)}
                        {schema.categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                      </select>
                    </Field>
                  </div>

                  {can('bs_translated_brief') && (
                    <Field label="Team summary" hint={`Explains the request to the developers.${hasClient ? ' Hidden from the client' : ''}`}>
                      <textarea rows={2} value={triage.bs_translated_brief} onChange={(e) => set({ bs_translated_brief: e.target.value })} />
                    </Field>
                  )}
                  {hasClient && can('client_status_note') && (
                    <>
                      <Field label="Status update for the client">
                        <textarea rows={2} value={triage.client_status_note} onChange={(e) => set({ client_status_note: e.target.value })} />
                      </Field>
                      {quickReplies.length > 0 && (
                        <Field label="Use a quick reply"><select value="" onChange={(e) => set({ client_status_note: quickReplies.find((r) => r.id === e.target.value)?.content })}>
                          <option value="">-- Choose a text --</option>
                          {quickReplies.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
                        </select></Field>
                      )}
                    </>
                  )}
                  <Field label={`Internal remarks${nextStatus?.requires_remarks ? ' * (required)' : ''}`}>
                    <textarea rows={2} disabled={!can('remarks')} value={triage.remarks} onChange={(e) => set({ remarks: e.target.value })} />
                  </Field>
                  {hasClient && <CheckField label="Visible to the client" disabled={!can('is_client_visible')} checked={triage.is_client_visible} onChange={(is_client_visible) => set({ is_client_visible })} />}

                  <div style={{ padding: '10px', borderRadius: '8px', border: '1px solid var(--border-subtle)', backgroundColor: 'var(--bg-card-subtle)' }}>
                    <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', fontWeight: 600 }}>
                      <input type="checkbox" disabled={!can('is_blocked')} checked={triage.is_blocked} onChange={(e) => set({ is_blocked: e.target.checked })} />
                      <ShieldAlert size={14} color="var(--urgent-dot)" />
                      <span>Mark as blocked</span>
                    </label>
                    {triage.is_blocked && (
                      <input
                        type="text"
                        aria-label="Blocker reason"
                        disabled={!can('blocker_reason')}
                        value={triage.blocker_reason}
                        onChange={(e) => set({ blocker_reason: e.target.value })}
                        placeholder="What is blocking it?"
                        style={{ width: '100%', height: '32px', padding: '0 8px', marginTop: '8px' }}
                      />
                    )}
                  </div>

                  <AdvancedOptions key={ticket.id} title="Time limit, emails and notes" defaultOpen={triage.sla_enabled || Boolean(ticket.meeting_notes?.length)}>
                  <div style={{ padding: '10px', borderRadius: '8px', border: '1px solid var(--border-subtle)', backgroundColor: 'var(--bg-card-subtle)', display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: '8px' }}>
                    <CheckField label="Time limit (SLA)" disabled={!canSetSla} checked={triage.sla_enabled} onChange={(sla_enabled) => set({ sla_enabled })} />
                    {triage.sla_enabled && (
                      <DurationInput
                        key={ticket.sla?.minutes}
                        label="Time limit"
                        disabled={!canSetSla}
                        minutes={triage.sla_minutes}
                        onChange={(sla_minutes) => set({ sla_minutes })}
                        placeholder={formatMinutes(schema.sla_minutes?.[triage.severity])}
                      />
                    )}
                    {canSetSla && triage.sla_enabled && <small style={{ color: 'var(--text-subtle)' }}>A changed time limit counts from the moment you save.</small>}
                  </div>

                  {ticket.routing_preview && (
                    <div style={{ fontSize: '11.5px', color: 'var(--text-subtle)', padding: '8px 10px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)' }}>
                      <div><strong>Responsible for emails:</strong> {ticket.routing_preview.leader}</div>
                      <div><strong>To:</strong> {ticket.routing_preview.to_emails.join(', ') || '-'}</div>
                      <div><strong>CC:</strong> {ticket.routing_preview.cc_emails.join(', ') || '-'}</div>
                    </div>
                  )}

                  {ticket.meeting_notes && ticket.meeting_notes.length > 0 && (
                    <div style={{ fontSize: '11.5px', padding: '8px 10px', borderRadius: '6px', border: '1px solid var(--border-subtle)' }}>
                      <div style={{ fontWeight: 600, display: 'flex', alignItems: 'center', gap: '5px', marginBottom: '4px' }}>
                        <Calendar size={12} /> Linked Meeting Notes
                      </div>
                      {ticket.meeting_notes.map((m) => (
                        <div key={m.id} style={{ color: 'var(--text-muted)' }}>• {m.title}</div>
                      ))}
                    </div>
                  )}
                  </AdvancedOptions>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
};
