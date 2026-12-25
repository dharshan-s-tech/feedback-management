import React, { useState } from 'react';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Clock, MessageSquare, Shield, Mail, ShieldCheck, Plus, RotateCcw, RefreshCw } from 'lucide-react';
import { apiFetch, Archetype, ProjectItem, WorkflowStatusItem } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { landingRoute, PAGE_NAMES } from '../lib/access';
import { useStaggerEntrance } from '../lib/motion';
import { useConfirm } from '../lib/confirm';
import { useOptions } from '../lib/options';
import { RoleRow } from '../lib/people';
import { refreshTicketData } from '../lib/refresh';
import { readable } from '../lib/text';
import { useDebounced } from '../lib/useDebounced';
import { usePagedList } from '../lib/usePagedList';
import { useSubmit } from '../lib/useSubmit';
import { DownloadButton, FormError, StatusBadge, TableNote } from '../components/Feedback';
import { ListControls, Pager } from '../components/ListControls';
import { QuickRepliesPanel } from '../components/QuickRepliesPanel';
import { MailboxModal, MailboxProvider, MailboxRow, RoleModal, StatusModal } from '../components/SettingsModals';
import { PermissionRow } from '../components/PermissionPicker';
import { Tabs } from '../components/Tabs';

const TABS = [
  { key: 'statuses', label: 'Ticket Statuses', icon: Clock, permissions: ['status:manage'] },
  { key: 'roles', label: 'Roles & Permissions', icon: Shield, permissions: ['role:manage'] },
  { key: 'replies', label: 'Quick Replies', icon: MessageSquare, permissions: ['ticket:publish_client_update'] },
  { key: 'mailboxes', label: 'Connected Email Inboxes', icon: Mail, permissions: ['email_route:manage'] },
  { key: 'logs', label: 'Activity & Email Log', icon: ShieldCheck, permissions: ['audit:view', 'email_log:view'] },
] as const;

const PANELS = { statuses: StatusesPanel, roles: RolesPanel, replies: QuickRepliesPanel, mailboxes: MailboxesPanel, logs: LogsPanel };

const PAGE_SIZE = 25;
const smallButton = { padding: '3px 9px', fontSize: '11.5px' };
const column = { display: 'flex', flexDirection: 'column', gap: '12px' } as const;
const when = (value: string | null) => (value ? new Date(value).toLocaleString() : '—');
const yesNo = (value: boolean) => (value ? 'Yes' : 'No');

export const SettingsAndLogsPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const tabs = TABS.filter((t) => t.permissions.some(hasPermission));
  const [tab, setTab] = useState(tabs[0]?.key);
  const animRef = useStaggerEntrance('.set-anim', [tab]);
  const Panel = tab && PANELS[tab];

  return (
    <div ref={animRef} className="page-canvas">
      <div className="set-anim" style={{ marginBottom: '18px' }}>
        <h1 style={{ fontSize: '23px', fontWeight: 700 }}>{PAGE_NAMES.settings}</h1>
        <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
          Ticket statuses, roles, quick replies, connected email inboxes, and the history of what happened.
        </p>
      </div>

      <div className="set-anim" style={{ marginBottom: '16px' }}><Tabs items={tabs} value={tab} onChange={setTab} /></div>

      {Panel ? <div className="set-anim"><Panel /></div> : <p style={{ fontSize: '13px' }}>Your role has no access to any settings.</p>}
    </div>
  );
};

function StatusesPanel() {
  const confirm = useConfirm();
  const queryClient = useQueryClient();
  const { submit, submitting, error } = useSubmit();
  const [editing, setEditing] = useState<WorkflowStatusItem | 'new' | null>(null);
  const query = useQuery({
    queryKey: ['statuses', 'global'],
    queryFn: () => apiFetch<{ data: WorkflowStatusItem[] }>('/statuses?include_archived=true'),
  });
  const statuses = query.data?.data || [];
  const list = usePagedList(statuses, (s) => `${s.name} ${s.client_label} ${s.status}`);

  const refresh = async () => {
    await Promise.all(['statuses', 'ticket-schema'].map((key) => queryClient.invalidateQueries({ queryKey: [key] })));
    await refreshTicketData(queryClient);
  };

  const toggleArchived = (s: WorkflowStatusItem) =>
    submit(async () => {
      await apiFetch(`/statuses/${s.id}`, { method: 'PATCH', body: JSON.stringify({ status: s.status === 'active' ? 'archived' : 'active' }) });
      await refresh();
    });

  const remove = async (s: WorkflowStatusItem) => {
    if (!(await confirm({ title: 'Delete status', text: `The status ${s.name} is deleted for all projects.`, confirmLabel: 'Delete' }))) return;
    return submit(async () => {
      await apiFetch(`/statuses/${s.id}`, { method: 'DELETE' });
      await refresh();
    });
  };

  return (
    <div style={column}>
      <FormError message={error} />
      <ListControls list={list} placeholder="Search statuses">
        <button type="button" className="btn-primary" onClick={() => setEditing('new')}><Plus size={14} /> Add Status</button>
      </ListControls>
      <div className="ops-card" style={{ padding: 0 }}>
        <table className="ops-table">
          <thead><tr><th>Name</th><th>Clients See</th><th>Closed</th><th>Counts Open Time</th><th>Remarks</th><th>Deadline</th><th>Moves On</th><th></th></tr></thead>
          <tbody>
            <TableNote colSpan={8} query={query} isEmpty={list.visible.length === 0} empty="No matching statuses." />
            {list.visible.map((s) => (
              <tr key={s.id} style={{ opacity: s.status === 'active' ? 1 : 0.55 }}>
                <td style={{ fontWeight: 600 }}>
                  <StatusBadge status={s} />{s.status === 'active' ? '' : ' (archived)'}
                  {s.status === 'active' && statuses.some((o) => o.id !== s.id && o.status === 'active' && o.name.toLowerCase() === s.name.toLowerCase()) && (
                    <div style={{ fontSize: '11px', fontWeight: 500, color: 'var(--urgent-text)', marginTop: '3px' }}>Another status has the same name. Rename one of them.</div>
                  )}
                </td>
                <td>{s.client_label}</td>
                <td>{yesNo(s.is_closed)}</td>
                <td>{yesNo(s.is_aging)}</td>
                <td>{s.requires_remarks ? 'Required' : '—'}</td>
                <td>{s.requires_deadline ? 'Required' : '—'}</td>
                <td>{s.auto_close_hours ? `${s.auto_target_status_name} after ${s.auto_close_hours}h` : '—'}</td>
                <td>
                  <div style={{ display: 'flex', gap: '6px' }}>
                    <button type="button" className="btn-secondary" style={smallButton} onClick={() => setEditing(s)}>Edit</button>
                    <button type="button" disabled={submitting} className="btn-secondary" style={smallButton} onClick={() => toggleArchived(s)}>
                      {s.status === 'active' ? 'Archive' : 'Restore'}
                    </button>
                    <button type="button" disabled={submitting} className="btn-secondary" style={smallButton} onClick={() => remove(s)}>Delete</button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editing && (
        <StatusModal
          status={editing === 'new' ? undefined : editing}
          statuses={statuses}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            await refresh();
            setEditing(null);
          }}
        />
      )}
    </div>
  );
}

function RolesPanel() {
  const confirm = useConfirm();
  const queryClient = useQueryClient();
  const { user, refreshUser, startPreview } = useAuth();
  const navigate = useNavigate();
  const { labelOf } = useOptions();
  const { submit, submitting, error } = useSubmit();
  const [editing, setEditing] = useState<RoleRow | 'new' | null>(null);
  const query = useQuery({ queryKey: ['rbac-roles'], queryFn: () => apiFetch<{ data: RoleRow[] }>('/rbac/roles') });
  const permissions = useQuery({ queryKey: ['rbac-perms'], queryFn: () => apiFetch<{ data: PermissionRow[] }>('/rbac/permissions') });
  const list = usePagedList(query.data?.data || [], (r) => `${r.name} ${r.slug} ${labelOf('archetypes', r.dashboard_archetype)}`);

  const viewAs = (r: RoleRow) => {
    startPreview(r);
    navigate(landingRoute(r.dashboard_archetype as Archetype));
  };

  const remove = async (r: RoleRow) => {
    if (!(await confirm({ title: 'Delete role', text: `The role ${r.name} is deleted. This only works while nobody has it.`, confirmLabel: 'Delete' }))) return;
    return submit(async () => {
      await apiFetch(`/rbac/roles/${r.id}`, { method: 'DELETE' });
      await query.refetch();
    });
  };

  return (
    <div style={column}>
      <FormError message={error || permissions.error?.message} />
      <ListControls list={list} placeholder="Search roles">
        <button type="button" className="btn-primary" disabled={!permissions.data} onClick={() => setEditing('new')}><Plus size={14} /> Create Role</button>
      </ListControls>
      <div className="ops-card" style={{ padding: 0 }}>
        <table className="ops-table">
          <thead><tr><th>Role</th><th>Account Type</th><th>Access Level</th><th>Permissions</th><th>Status</th><th></th></tr></thead>
          <tbody>
            <TableNote colSpan={6} query={query} isEmpty={list.visible.length === 0} empty="No matching roles." />
            {list.visible.map((r) => (
              <tr key={r.id}>
                <td>
                  <strong>{r.name}</strong>
                  {r.description && <div style={{ fontSize: '11.5px', color: 'var(--text-subtle)' }}>{r.description}</div>}
                </td>
                <td><span className="badge badge-progress">{labelOf('archetypes', r.dashboard_archetype)}</span></td>
                <td className="font-mono">{r.hierarchy_rank}</td>
                <td>{r.permissions.length}</td>
                <td>{r.is_active ? 'Active' : 'Inactive'}</td>
                <td>
                  <div style={{ display: 'flex', gap: '6px' }}>
                    <button type="button" className="btn-secondary" style={smallButton} disabled={!permissions.data} onClick={() => setEditing(r)}>
                      {r.can_manage ? 'Edit' : 'View'}
                    </button>
                    {user?.has_all_permissions && r.is_active && r.id !== user.role.id && (
                      <button type="button" className="btn-secondary" style={smallButton} title={`See the site as ${r.name}`} onClick={() => viewAs(r)}>View as</button>
                    )}
                    {r.can_manage && !r.is_system_default && (
                      <button type="button" disabled={submitting} className="btn-secondary" style={smallButton} onClick={() => remove(r)}>Delete</button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editing && (
        <RoleModal
          role={editing === 'new' ? undefined : editing}
          permissions={permissions.data?.data || []}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            await Promise.all(['rbac-roles', 'rbac-users'].map((key) => queryClient.invalidateQueries({ queryKey: [key] })));
            await refreshUser();
            setEditing(null);
          }}
        />
      )}
    </div>
  );
}

function MailboxesPanel() {
  const confirm = useConfirm();
  const { submit, submitting, error } = useSubmit();
  const [editing, setEditing] = useState<MailboxRow | 'new' | null>(null);
  const providers = useQuery({
    queryKey: ['mailbox-providers'],
    queryFn: () =>
      apiFetch<{ polling_enabled: boolean; default_interval_seconds: number; data: MailboxProvider[] }>('/notifications/mailbox-providers'),
  });
  const query = useQuery({
    queryKey: ['mailboxes'],
    queryFn: () => apiFetch<{ data: MailboxRow[] }>('/notifications/mailboxes'),
    // Follow a requested sync closely, otherwise just keep the status fresh
    refetchInterval: (q) => (q.state.data?.data.some((m) => m.sync_pending) ? 2_000 : 30_000),
  });
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects') });
  const list = usePagedList(query.data?.data || [], (m) => `${m.mailbox_address} ${m.provider_label} ${m.sync_status_label}`);
  const pollingEnabled = providers.data?.polling_enabled ?? true;

  const syncNow = (m: MailboxRow) =>
    submit(async () => {
      await apiFetch(`/notifications/mailboxes/${m.id}/sync`, { method: 'POST' });
      await query.refetch();
    });

  const remove = async (m: MailboxRow) => {
    if (!(await confirm({ title: 'Disconnect inbox', text: `New emails to ${m.mailbox_address} no longer become tickets. Existing tickets stay.`, confirmLabel: 'Disconnect' }))) return;
    return submit(async () => {
      await apiFetch(`/notifications/mailboxes/${m.id}`, { method: 'DELETE' });
      await query.refetch();
    });
  };

  return (
    <div style={column}>
      <FormError message={error || providers.error?.message} />
      {!pollingEnabled && <FormError message="Checking inboxes is switched off on this server. Only emails sent by a mail gateway arrive." />}
      <ListControls list={list} placeholder="Search inboxes">
        <button type="button" className="btn-primary" disabled={!providers.data} onClick={() => setEditing('new')}><Plus size={14} /> Connect Inbox</button>
      </ListControls>
      <div className="ops-card" style={{ padding: 0 }}>
        <table className="ops-table">
          <thead><tr><th>Inbox</th><th>Provider</th><th>Project</th><th>Status</th><th>Last Check</th><th>New Emails</th><th></th></tr></thead>
          <tbody>
            <TableNote colSpan={7} query={query} isEmpty={list.visible.length === 0} empty="No inboxes connected yet." />
            {list.visible.map((m) => (
              <tr key={m.id}>
                <td className="font-mono">{m.mailbox_address}</td>
                <td>{m.provider_label}</td>
                <td>{projects.data?.data.find((p) => p.id === m.project_id)?.name ?? 'Decided per email'}</td>
                <td>
                  <span className={`badge ${!m.is_active ? 'badge-normal' : m.last_sync_status === 'error' ? 'badge-critical' : m.last_sync_status === 'ok' || !m.is_polled ? 'badge-resolved' : 'badge-normal'}`}>
                    {!m.is_active ? 'Paused' : m.sync_pending ? 'Checking...' : m.is_polled ? m.sync_status_label : 'Receives from mail gateway'}
                  </span>
                  {m.last_error && <div role="alert" style={{ fontSize: '11.5px', color: 'var(--urgent-text)', marginTop: '4px', maxWidth: '320px' }}>{m.last_error}</div>}
                </td>
                <td style={{ fontSize: '12px' }}>
                  {when(m.last_sync_at)}
                  {m.last_sync_status === 'error' && m.last_success_at && <div style={{ color: 'var(--text-subtle)' }}>Last success: {when(m.last_success_at)}</div>}
                </td>
                <td>{m.is_polled ? m.last_sync_count : '—'}</td>
                <td>
                  <div style={{ display: 'flex', gap: '6px' }}>
                    {m.is_polled && (
                      <button type="button" className="btn-secondary" style={smallButton} disabled={submitting || !m.is_active || m.sync_pending || !pollingEnabled} onClick={() => syncNow(m)}>
                        <RefreshCw size={12} /> Check Now
                      </button>
                    )}
                    <button type="button" className="btn-secondary" style={smallButton} disabled={!providers.data} onClick={() => setEditing(m)}>Edit</button>
                    <button type="button" className="btn-secondary" style={smallButton} disabled={submitting} onClick={() => remove(m)}>Delete</button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editing && providers.data && (
        <MailboxModal
          mailbox={editing === 'new' ? undefined : editing}
          providers={providers.data.data}
          defaultInterval={providers.data.default_interval_seconds}
          pollingEnabled={pollingEnabled}
          projects={projects.data?.data || []}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            await query.refetch();
            setEditing(null);
          }}
        />
      )}
    </div>
  );
}

function LogsPanel() {
  const { hasPermission } = useAuth();
  return (
    <div style={{ ...column, gap: '24px' }}>
      {hasPermission('audit:view') && <AuditLog />}
      {hasPermission('email_log:view') && <EmailLog />}
    </div>
  );
}

interface AuditRow {
  id: string;
  ticket_id?: string | null;
  actor_name: string;
  action: string;
  what_changed: string;
  can_recover: boolean;
  created_at: string;
}

const NO_AUDIT_FILTER = { search: '', ids: '', project_id: '', action: '', date_from: '', date_to: '' };

const toQuery = (values: Record<string, string>) => new URLSearchParams(Object.entries(values).filter(([, v]) => v)).toString();

function AuditLog() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const { submit, submitting, error } = useSubmit();
  const [filter, setFilter] = useState(NO_AUDIT_FILTER);
  const [page, setPage] = useState(1);
  const [verdict, setVerdict] = useState('');
  const settled = useDebounced(filter);
  const change = (patch: Partial<typeof filter>) => {
    setFilter({ ...filter, ...patch });
    setPage(1);
  };

  const query = useQuery({
    queryKey: ['audit-logs', settled, page],
    queryFn: () => apiFetch<{ data: AuditRow[]; total: number }>(`/audit-logs?${toQuery({ ...settled, page: String(page), page_size: String(PAGE_SIZE) })}`),
    placeholderData: keepPreviousData,
  });
  const actions = useQuery({ queryKey: ['audit-actions'], queryFn: () => apiFetch<{ data: string[] }>('/audit-logs/actions') });
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects') });
  const rows = query.data?.data || [];
  const total = query.data?.total ?? 0;

  const recover = (ticketId: string) =>
    submit(async () => {
      await apiFetch(`/audit-logs/recover/${ticketId}`, { method: 'POST' });
      await query.refetch();
      await refreshTicketData(queryClient);
    });

  const verify = () =>
    submit(async () => {
      setVerdict('');
      const res = await apiFetch<{ verified: boolean; records_audited: number }>('/audit-logs/verify');
      if (!res.verified) throw new Error('The activity log was changed outside the application. Check the server logs and your backups.');
      setVerdict(`✓ All ${res.records_audited} entries are intact.`);
    });

  return (
    <section style={column}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
        <h2 style={{ fontWeight: 700, fontSize: '14px' }}>Activity Log & Deleted Tickets</h2>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
          {verdict && <span role="status" style={{ fontSize: '12px', color: 'var(--resolved-text)' }}>{verdict}</span>}
          <button type="button" onClick={verify} disabled={submitting} className="btn-secondary"><ShieldCheck size={13} /> Check Activity Log Integrity</button>
          <button type="button" onClick={() => query.refetch()} className="btn-secondary"><RefreshCw size={13} /> Refresh</button>
          <DownloadButton path="/audit-logs/export.csv" fileName="opsdesk-audit-log.csv" label="Download as CSV" />
        </div>
      </div>
      <FormError message={error} />
      <div className="ops-form-grid" style={{ alignItems: 'end' }}>
        <label className="ops-field"><span>Search</span><input type="search" value={filter.search} onChange={(e) => change({ search: e.target.value })} placeholder="User, action or details" /></label>
        <label className="ops-field"><span>Ticket numbers (No.)</span><input value={filter.ids} onChange={(e) => change({ ids: e.target.value })} placeholder="101, 102" /></label>
        <label className="ops-field">
          <span>Project</span>
          <select value={filter.project_id} onChange={(e) => change({ project_id: e.target.value })}>
            <option value="">All projects</option>
            {(projects.data?.data || []).map((p) => <option key={p.id} value={p.id}>{p.name} ({p.code})</option>)}
          </select>
        </label>
        <label className="ops-field">
          <span>Action</span>
          <select value={filter.action} onChange={(e) => change({ action: e.target.value })}>
            <option value="">All actions</option>
            {(actions.data?.data || []).map((a) => <option key={a} value={a}>{readable(a)}</option>)}
          </select>
        </label>
        <label className="ops-field"><span>From</span><input type="date" value={filter.date_from} onChange={(e) => change({ date_from: e.target.value })} /></label>
        <label className="ops-field"><span>To</span><input type="date" value={filter.date_to} onChange={(e) => change({ date_to: e.target.value })} /></label>
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
        <Pager page={page} pages={Math.max(1, Math.ceil(total / PAGE_SIZE))} total={total} onPage={setPage} />
        <button type="button" className="btn-secondary" style={smallButton} onClick={() => change(NO_AUDIT_FILTER)}>Clear filters</button>
      </div>
      <div className="ops-card" style={{ padding: 0 }}>
        <table className="ops-table">
          <thead><tr><th>Time</th><th>User</th><th>Action</th><th>Details</th><th></th></tr></thead>
          <tbody>
            <TableNote colSpan={5} query={query} isEmpty={rows.length === 0} empty="No matching events." />
            {rows.map((r) => (
              <tr key={r.id}>
                <td style={{ fontSize: '12px', whiteSpace: 'nowrap' }}>{when(r.created_at)}</td>
                <td>{r.actor_name}</td>
                <td><span className="badge badge-progress" title={r.action}>{readable(r.action)}</span></td>
                <td>{r.what_changed}</td>
                <td>
                  {r.can_recover && r.ticket_id && hasPermission('audit:recover') && (
                    <button type="button" disabled={submitting} onClick={() => recover(r.ticket_id!)} className="btn-primary" style={smallButton}>
                      <RotateCcw size={12} /> Restore
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

interface EmailLogRow {
  id: string;
  event_type: string;
  sender_email: string | null;
  to_emails: string[];
  subject: string;
  preview: string | null;
  status: string;
  error_message: string | null;
  can_retry: boolean;
  created_at: string;
}

function EmailLog() {
  const { user, hasPermission } = useAuth();
  const { submit, submitting, error } = useSubmit();
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const [testAddress, setTestAddress] = useState(user?.email ?? '');
  const [msg, setMsg] = useState('');
  const settled = useDebounced(search);
  const canSend = hasPermission('email_route:manage');
  const confirm = useConfirm();

  const query = useQuery({
    queryKey: ['email-logs', settled, status, page],
    queryFn: () =>
      apiFetch<{ data: EmailLogRow[]; total: number; statuses: string[]; waiting: number }>(
        `/notifications/email-logs?${toQuery({ search: settled, status_filter: status, page: String(page), limit: String(PAGE_SIZE) })}`
      ),
    placeholderData: keepPreviousData,
  });
  const rows = query.data?.data || [];
  const total = query.data?.total ?? 0;

  const retry = (row: EmailLogRow) =>
    submit(async () => {
      setMsg('');
      const res = await apiFetch<{ delivery_status: string }>(`/notifications/email-logs/${row.id}/retry`, { method: 'POST' });
      await query.refetch();
      setMsg(`Email to ${row.to_emails.join(', ')}: ${res.delivery_status}.`);
    });

  // An email from an unknown sender: make it a ticket, or put it aside
  const decide = async (row: EmailLogRow, decision: 'accept' | 'discard') => {
    if (decision === 'discard' && !(await confirm({ title: 'Discard email', text: `The email from ${row.sender_email} does not become a ticket.`, confirmLabel: 'Discard' }))) return;
    await submit(async () => {
      setMsg('');
      const res = await apiFetch<{ ticket_number?: string }>(`/notifications/email-logs/${row.id}/${decision}`, { method: 'POST' });
      await query.refetch();
      setMsg(res.ticket_number ? `The email was added to ticket #${res.ticket_number}.` : 'The email was discarded.');
    });
  };

  const sendTest = (e: React.FormEvent) => {
    e.preventDefault();
    return submit(async () => {
      setMsg('');
      const res = await apiFetch<{ delivery_status: string; error: string | null }>('/notifications/test-email', {
        method: 'POST',
        body: JSON.stringify({ to_email: testAddress.trim() }),
      });
      await query.refetch();
      if (res.error) throw new Error(`Test email ${res.delivery_status}: ${res.error}`);
      setMsg(`Test email: ${res.delivery_status}.`);
    });
  };

  return (
    <section style={column}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
        <h2 style={{ fontWeight: 700, fontSize: '14px' }}>Sent and Received Emails</h2>
        {canSend && (
          <form onSubmit={sendTest} style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <input type="email" required aria-label="Send a test email to" value={testAddress} onChange={(e) => setTestAddress(e.target.value)} style={{ height: '34px', padding: '0 10px' }} />
            <button type="submit" disabled={submitting} className="btn-secondary"><Mail size={13} /> Send test email</button>
          </form>
        )}
      </div>
      <FormError message={error} />
      {msg && <p role="status" style={{ fontSize: '12.5px' }}>{msg}</p>}
      <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
        <input type="search" aria-label="Search emails" placeholder="Recipient, subject or event" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} style={{ flex: '1 1 200px', maxWidth: '340px', height: '34px', padding: '0 10px' }} />
        <select aria-label="Delivery status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} style={{ height: '34px', padding: '0 8px' }}>
          <option value="">All statuses</option>
          {(query.data?.statuses || []).map((s) => <option key={s} value={s}>{readable(s)}</option>)}
        </select>
        {!!query.data?.waiting && !status && (
          <button type="button" className="btn-secondary" onClick={() => { setStatus('waiting_for_review'); setPage(1); }}>
            <Mail size={13} /> Emails waiting for review: {query.data.waiting}
          </button>
        )}
        <Pager page={page} pages={Math.max(1, Math.ceil(total / PAGE_SIZE))} total={total} onPage={setPage} />
      </div>
      <div className="ops-card" style={{ padding: 0 }}>
        <table className="ops-table">
          <thead><tr><th>Time</th><th>Event</th><th>From / To</th><th>Subject</th><th>Status</th><th></th></tr></thead>
          <tbody>
            <TableNote colSpan={6} query={query} isEmpty={rows.length === 0} empty="No matching emails." />
            {rows.map((e) => (
              <tr key={e.id}>
                <td style={{ fontSize: '12px' }}>{when(e.created_at)}</td>
                <td style={{ fontSize: '12px' }}>{readable(e.event_type)}</td>
                <td style={{ fontSize: '12px', overflowWrap: 'anywhere' }}>{e.sender_email && <div>From: {e.sender_email}</div>}{e.sender_email && 'To: '}{e.to_emails.join(', ')}</td>
                <td>
                  {e.subject}
                  {e.preview && <div style={{ fontSize: '12px', color: 'var(--text-subtle)', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', marginTop: '3px' }}>{e.preview}</div>}
                </td>
                <td>
                  <span className={`badge ${e.status === 'failed' ? 'badge-critical' : ['queued', 'discarded'].includes(e.status) ? 'badge-normal' : e.preview ? 'badge-high' : 'badge-resolved'}`}>{readable(e.status)}</span>
                  {e.error_message && <div style={{ fontSize: '11px', color: 'var(--urgent-text)', marginTop: '3px' }}>{e.error_message}</div>}
                </td>
                <td>
                  {canSend && e.can_retry && (
                    <button type="button" disabled={submitting} className="btn-secondary" style={smallButton} onClick={() => retry(e)}>Send again</button>
                  )}
                  {canSend && e.preview && (
                    <div style={{ display: 'flex', gap: '6px' }}>
                      <button type="button" disabled={submitting} className="btn-secondary" style={smallButton} onClick={() => decide(e, 'accept')}>Accept</button>
                      <button type="button" disabled={submitting} className="btn-secondary" style={smallButton} onClick={() => decide(e, 'discard')}>Discard</button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
