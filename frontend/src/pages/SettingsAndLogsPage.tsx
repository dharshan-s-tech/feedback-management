import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Clock, Shield, Mail, ShieldCheck, Plus, RotateCcw, RefreshCw, Download } from 'lucide-react';
import { API_BASE, apiFetch, WorkflowStatusItem } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useStaggerEntrance } from '../lib/motion';

export const SettingsAndLogsPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<'statuses' | 'roles' | 'mailboxes' | 'logs'>('statuses');

  const { data: statusesRes, refetch: refetchStatuses } = useQuery({
    queryKey: ['statuses', 'global'],
    queryFn: () => apiFetch<{ data: WorkflowStatusItem[] }>('/statuses?include_archived=true'),
    enabled: tab === 'statuses',
  });

  const { data: rolesRes, refetch: refetchRoles } = useQuery({
    queryKey: ['rbac-roles'],
    queryFn: () =>
      apiFetch<{
        data: Array<{ id: string; slug: string; name: string; dashboard_archetype: string; hierarchy_rank: number; permissions: string[] }>;
      }>('/rbac/roles'),
    enabled: tab === 'roles',
  });

  const { data: permsRes } = useQuery({
    queryKey: ['rbac-perms'],
    queryFn: () => apiFetch<{ data: Array<{ id: string; key: string }> }>('/rbac/permissions'),
    enabled: tab === 'roles',
  });

  const { data: mailboxesRes, refetch: refetchMailboxes } = useQuery({
    queryKey: ['mailboxes'],
    queryFn: () =>
      apiFetch<{ data: Array<{ id: string; provider: string; mailbox_address: string; last_sync_status: string }> }>(
        '/notifications/mailboxes'
      ),
    enabled: tab === 'mailboxes',
  });

  const [auditDraft, setAuditDraft] = useState({ search: '', ids: '' });
  const [auditFilter, setAuditFilter] = useState(auditDraft);
  const { data: auditRes, refetch: refetchAudit } = useQuery({
    queryKey: ['audit-logs', 'settings', auditFilter],
    queryFn: () =>
      apiFetch<{
        data: Array<{
          id: string;
          ticket_id?: string | null;
          ticket_serial_no?: number | null;
          actor_name: string;
          action: string;
          what_changed: string;
          can_recover: boolean;
          created_at: string;
        }>;
      }>(`/audit-logs?${new URLSearchParams(auditFilter)}`),
    enabled: tab === 'logs' && hasPermission('audit:view'),
  });

  const { data: emailLogsRes, refetch: refetchEmailLogs } = useQuery({
    queryKey: ['email-logs'],
    queryFn: () =>
      apiFetch<{
        data: Array<{ id: string; direction: string; event_type: string; to_emails: string[]; subject: string; status: string; created_at: string }>;
      }>('/notifications/email-logs'),
    enabled: tab === 'logs' && hasPermission('email_log:view'),
  });

  // Status form
  const [stName, setStName] = useState('');
  const [stClientLabel, setStClientLabel] = useState('In Progress');
  const [stClosed, setStClosed] = useState(false);
  const [stAging, setStAging] = useState(true);
  const [stRemarks, setStRemarks] = useState(false);
  const [stAutoHours, setStAutoHours] = useState('');

  // Role form
  const [rSlug, setRSlug] = useState('');
  const [rName, setRName] = useState('');
  const [rArchetype, setRArchetype] = useState<'admin' | 'business_support' | 'developer' | 'client'>('developer');
  const [rRank, setRRank] = useState(30);
  const [rPerms, setRPerms] = useState<string[]>(['ticket:create_internal', 'ticket:update_dev_status', 'ticket:comment_internal']);

  // Mailbox form
  const [mbAddress, setMbAddress] = useState('');
  const [mbProvider, setMbProvider] = useState('gmail_oauth');

  const animRef = useStaggerEntrance('.set-anim', [tab]);

  const handleAddStatus = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch('/statuses', {
      method: 'POST',
      body: JSON.stringify({
        name: stName,
        client_label: stClientLabel,
        is_closed: stClosed,
        is_aging: stAging,
        requires_remarks: stRemarks,
        auto_close_hours: stAutoHours ? Number(stAutoHours) : null,
        auto_target_status_name: stAutoHours ? 'Closed' : null,
      }),
    });
    setStName('');
    setStAutoHours('');
    await refetchStatuses();
  };

  const handleCreateRole = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch('/rbac/roles', {
      method: 'POST',
      body: JSON.stringify({
        slug: rSlug,
        name: rName,
        dashboard_archetype: rArchetype,
        ticket_form_mode: rArchetype,
        hierarchy_rank: rRank,
        permission_keys: rPerms,
      }),
    });
    setRSlug('');
    setRName('');
    await refetchRoles();
  };

  const handleSaveMailbox = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch('/notifications/mailboxes', {
      method: 'POST',
      body: JSON.stringify({ provider: mbProvider, mailbox_address: mbAddress }),
    });
    setMbAddress('');
    await refetchMailboxes();
  };

  const handleRecover = async (ticketId: string) => {
    await apiFetch(`/audit-logs/recover/${ticketId}`, { method: 'POST' });
    await refetchAudit();
    await queryClient.invalidateQueries({ queryKey: ['tickets'] });
  };

  return (
    <div ref={animRef} className="page-canvas">
      <div className="set-anim" style={{ marginBottom: '18px' }}>
        <h1 style={{ fontSize: '23px', fontWeight: 700 }}>System Settings & Logs</h1>
        <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
          Rarely changed workspace defaults: workflow statuses, custom roles, source mailboxes, and audit/email history.
        </p>
      </div>

      <div className="set-anim" style={{ display: 'flex', gap: '8px', marginBottom: '16px', flexWrap: 'wrap' }}>
        <button type="button" onClick={() => setTab('statuses')} className={tab === 'statuses' ? 'btn-primary' : 'btn-secondary'}>
          <Clock size={14} /> Workflow Statuses
        </button>
        {hasPermission('role:manage') && (
          <button type="button" onClick={() => setTab('roles')} className={tab === 'roles' ? 'btn-primary' : 'btn-secondary'}>
            <Shield size={14} /> Roles & Permissions
          </button>
        )}
        <button type="button" onClick={() => setTab('mailboxes')} className={tab === 'mailboxes' ? 'btn-primary' : 'btn-secondary'}>
          <Mail size={14} /> Source Mailboxes
        </button>
        <button type="button" onClick={() => setTab('logs')} className={tab === 'logs' ? 'btn-primary' : 'btn-secondary'}>
          <ShieldCheck size={14} /> Audit & Email Logs
        </button>
      </div>

      {tab === 'statuses' && (
        <div className="set-anim" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <form onSubmit={handleAddStatus} className="ops-card" style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            <div style={{ display: 'grid', gridTemplateColumns: '1.3fr 1.2fr 120px auto', gap: '10px' }}>
              <input type="text" required value={stName} onChange={(e) => setStName(e.target.value)} placeholder="Status Name (e.g. QA Review)" style={{ height: '34px', padding: '0 8px' }} />
              <input type="text" value={stClientLabel} onChange={(e) => setStClientLabel(e.target.value)} placeholder="Client Label" style={{ height: '34px', padding: '0 8px' }} />
              <input type="number" value={stAutoHours} onChange={(e) => setStAutoHours(e.target.value)} placeholder="Auto-close (h)" style={{ height: '34px', padding: '0 8px' }} />
              <button type="submit" className="btn-primary"><Plus size={14} /> Add Status</button>
            </div>
            <div style={{ display: 'flex', gap: '18px', fontSize: '12px' }}>
              <label style={{ display: 'flex', gap: '6px', alignItems: 'center' }}><input type="checkbox" checked={stClosed} onChange={(e) => setStClosed(e.target.checked)} /> Closed</label>
              <label style={{ display: 'flex', gap: '6px', alignItems: 'center' }}><input type="checkbox" checked={stAging} onChange={(e) => setStAging(e.target.checked)} /> Aging Active</label>
              <label style={{ display: 'flex', gap: '6px', alignItems: 'center' }}><input type="checkbox" checked={stRemarks} onChange={(e) => setStRemarks(e.target.checked)} /> Require Remarks</label>
            </div>
          </form>

          <div className="ops-card" style={{ padding: 0 }}>
            <table className="ops-table">
              <thead><tr><th>Name</th><th>Client Label</th><th>Closed</th><th>Aging</th><th>Remarks Req</th><th>Auto-Close</th></tr></thead>
              <tbody>
                {(statusesRes?.data || []).map((s) => (
                  <tr key={s.id}>
                    <td style={{ fontWeight: 600 }}>{s.name}</td>
                    <td>{s.client_label}</td>
                    <td>{s.is_closed ? 'Yes' : 'No'}</td>
                    <td>{s.is_aging ? 'Yes' : 'No'}</td>
                    <td>{s.requires_remarks ? 'Yes' : 'No'}</td>
                    <td className="font-mono" style={{ fontSize: '11.5px' }}>{s.auto_close_hours ? `${s.auto_close_hours}h` : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'roles' && (
        <div className="set-anim" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <form onSubmit={handleCreateRole} className="ops-card" style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr 90px', gap: '10px' }}>
              <input type="text" required value={rSlug} onChange={(e) => setRSlug(e.target.value)} placeholder="Slug (e.g. qa_lead)" style={{ height: '34px', padding: '0 8px' }} />
              <input type="text" required value={rName} onChange={(e) => setRName(e.target.value)} placeholder="Display Name" style={{ height: '34px', padding: '0 8px' }} />
              <select value={rArchetype} onChange={(e) => setRArchetype(e.target.value as any)} style={{ height: '34px', padding: '0 8px' }}>
                <option value="developer">Dashboard: Developer</option>
                <option value="business_support">Dashboard: Business Support</option>
                <option value="admin">Dashboard: Admin</option>
                <option value="client">Dashboard: Client</option>
              </select>
              <input type="number" min={1} max={99} value={rRank} onChange={(e) => setRRank(Number(e.target.value))} style={{ height: '34px', padding: '0 8px' }} />
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', fontSize: '11.5px', maxHeight: '130px', overflowY: 'auto', padding: '8px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)' }}>
              {(permsRes?.data || []).map((p) => (
                <label key={p.id} style={{ display: 'flex', alignItems: 'center', gap: '5px', width: '215px' }}>
                  <input type="checkbox" checked={rPerms.includes(p.key)} onChange={() => setRPerms((prev) => (prev.includes(p.key) ? prev.filter((k) => k !== p.key) : [...prev, p.key]))} />
                  <span className="font-mono">{p.key}</span>
                </label>
              ))}
            </div>
            <button type="submit" className="btn-primary" style={{ alignSelf: 'flex-end' }}>Create Custom Role</button>
          </form>

          <div className="ops-card" style={{ padding: 0 }}>
            <table className="ops-table">
              <thead><tr><th>Role</th><th>Portal View</th><th>Rank</th><th>Permissions</th></tr></thead>
              <tbody>
                {(rolesRes?.data || []).map((r) => (
                  <tr key={r.id}>
                    <td><strong>{r.name}</strong></td>
                    <td><span className="badge badge-progress">{r.dashboard_archetype}</span></td>
                    <td className="font-mono">{r.hierarchy_rank}</td>
                    <td>{r.permissions.length}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === 'mailboxes' && (
        <div className="ops-card set-anim" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <form onSubmit={handleSaveMailbox} style={{ display: 'grid', gridTemplateColumns: '1.5fr 1fr auto', gap: '10px' }}>
            <input type="email" required value={mbAddress} onChange={(e) => setMbAddress(e.target.value)} placeholder="support@company.com" style={{ height: '34px', padding: '0 10px' }} />
            <select value={mbProvider} onChange={(e) => setMbProvider(e.target.value)} style={{ height: '34px', padding: '0 8px' }}>
              <option value="gmail_oauth">Google Workspace / Gmail</option>
              <option value="ms_graph">Microsoft 365</option>
              <option value="webhook">Inbound Webhook</option>
            </select>
            <button type="submit" className="btn-primary">Save Mailbox</button>
          </form>
          <table className="ops-table">
            <thead><tr><th>Mailbox</th><th>Provider</th><th>Status</th></tr></thead>
            <tbody>
              {(mailboxesRes?.data || []).map((m) => (
                <tr key={m.id}><td className="font-mono">{m.mailbox_address}</td><td>{m.provider}</td><td><span className="badge badge-resolved">{m.last_sync_status}</span></td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'logs' && (
        <div className="set-anim" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={{ fontWeight: 700, fontSize: '14px' }}>Recent Audit Events & Soft-Delete Recovery</div>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button type="button" onClick={() => { refetchAudit(); refetchEmailLogs(); }} className="btn-secondary"><RefreshCw size={13} /> Refresh</button>
              <a href={`${API_BASE}/audit-logs/export.csv`} className="btn-secondary" style={{ textDecoration: 'none' }}><Download size={13} /> CSV</a>
            </div>
          </div>
          <form onSubmit={(e) => { e.preventDefault(); setAuditFilter(auditDraft); }} style={{ display: 'flex', gap: '8px' }}>
            <input type="search" aria-label="Search audit log" value={auditDraft.search} onChange={(e) => setAuditDraft({ ...auditDraft, search: e.target.value })} placeholder="Search user, action or details" style={{ flex: 1, height: '34px', padding: '0 10px' }} />
            <input type="text" aria-label="Trace ticket IDs" value={auditDraft.ids} onChange={(e) => setAuditDraft({ ...auditDraft, ids: e.target.value })} placeholder="Trace ticket IDs (e.g. 101, 102)" style={{ width: '240px', height: '34px', padding: '0 10px' }} />
            <button type="submit" className="btn-primary">Search</button>
          </form>
          <div className="ops-card" style={{ padding: 0 }}>
            <table className="ops-table">
              <thead><tr><th>Time</th><th>User</th><th>Action</th><th>Details</th><th></th></tr></thead>
              <tbody>
                {(auditRes?.data || []).map((r) => (
                  <tr key={r.id}>
                    <td style={{ fontSize: '12px', whiteSpace: 'nowrap' }}>{new Date(r.created_at).toLocaleString()}</td>
                    <td>{r.actor_name}</td>
                    <td><span className="badge badge-progress">{r.action}</span></td>
                    <td>{r.what_changed}</td>
                    <td>
                      {r.can_recover && r.ticket_id && hasPermission('audit:recover') && (
                        <button type="button" onClick={() => handleRecover(r.ticket_id!)} className="btn-primary" style={{ padding: '3px 9px', fontSize: '11.5px' }}>
                          <RotateCcw size={12} /> Recover
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div style={{ fontWeight: 700, fontSize: '14px' }}>Email Delivery Log</div>
          <div className="ops-card" style={{ padding: 0 }}>
            <table className="ops-table">
              <thead><tr><th>Time</th><th>Event</th><th>To</th><th>Subject</th><th>Status</th></tr></thead>
              <tbody>
                {(emailLogsRes?.data || []).slice(0, 10).map((e) => (
                  <tr key={e.id}>
                    <td style={{ fontSize: '12px' }}>{new Date(e.created_at).toLocaleString()}</td>
                    <td className="font-mono" style={{ fontSize: '11.5px' }}>{e.event_type}</td>
                    <td style={{ fontSize: '12px' }}>{e.to_emails.join(', ')}</td>
                    <td>{e.subject}</td>
                    <td><span className="badge badge-resolved">{e.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
