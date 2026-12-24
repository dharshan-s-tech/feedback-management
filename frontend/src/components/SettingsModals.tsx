import React, { useState } from 'react';
import { apiFetch, WorkflowStatusItem } from '../lib/api';
import { useOptions } from '../lib/options';
import { RoleRow } from '../lib/people';
import { useSubmit } from '../lib/useSubmit';
import { FormError } from './Feedback';
import { CheckField, Field, FormModal } from './Modal';

/** Creates a workflow status, or edits the given one. */
export const StatusModal: React.FC<{
  status?: WorkflowStatusItem;
  statuses: WorkflowStatusItem[];
  onClose: () => void;
  onSaved: () => Promise<void>;
}> = ({ status, statuses, onClose, onSaved }) => {
  const { submit, submitting, error } = useSubmit();
  const [form, setForm] = useState({
    name: status?.name ?? '',
    client_label: status?.client_label ?? '',
    description: status?.description ?? '',
    sort_order: String(status?.sort_order ?? Math.max(0, ...statuses.map((s) => s.sort_order)) + 1),
    is_closed: status?.is_closed ?? false,
    is_aging: status?.is_aging ?? true,
    requires_remarks: status?.requires_remarks ?? false,
    requires_deadline: status?.requires_deadline ?? false,
    auto_close_hours: status?.auto_close_hours ? String(status.auto_close_hours) : '',
    auto_target_status_name: status?.auto_target_status_name ?? '',
  });
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });
  const targets = statuses.filter((s) => s.is_closed && s.status === 'active' && s.id !== status?.id);

  const save = () =>
    submit(async () => {
      const hours = form.auto_close_hours ? Number(form.auto_close_hours) : null;
      await apiFetch(status ? `/statuses/${status.id}` : '/statuses', {
        method: status ? 'PATCH' : 'POST',
        body: JSON.stringify({
          ...form,
          name: form.name.trim(),
          client_label: form.client_label.trim(),
          description: form.description.trim() || null,
          sort_order: Number(form.sort_order),
          auto_close_hours: hours,
          auto_target_status_name: hours ? form.auto_target_status_name : null,
        }),
      });
      await onSaved();
    });

  return (
    <FormModal title={status ? `Edit ${status.name}` : 'Add Status'} submitLabel={status ? 'Save Changes' : 'Add Status'} onClose={onClose} onSubmit={save} submitting={submitting} error={error}>
      <div className="ops-form-grid">
        <Field label="Status name *"><input required minLength={2} maxLength={80} value={form.name} onChange={(e) => set({ name: e.target.value })} /></Field>
        <Field label="Label shown to clients *"><input required maxLength={80} value={form.client_label} onChange={(e) => set({ client_label: e.target.value })} /></Field>
      </div>
      <Field label="Description"><input value={form.description} onChange={(e) => set({ description: e.target.value })} /></Field>
      <div className="ops-form-grid">
        <CheckField label="Ticket is closed" checked={form.is_closed} onChange={(is_closed) => set({ is_closed })} />
        <CheckField label="Ticket keeps aging" checked={form.is_aging} onChange={(is_aging) => set({ is_aging })} />
        <CheckField label="Requires remarks" checked={form.requires_remarks} onChange={(requires_remarks) => set({ requires_remarks })} />
        <CheckField label="Requires a deadline" checked={form.requires_deadline} onChange={(requires_deadline) => set({ requires_deadline })} />
      </div>
      <div className="ops-form-grid">
        <Field label="Position in lists *"><input type="number" required value={form.sort_order} onChange={(e) => set({ sort_order: e.target.value })} /></Field>
        <Field label="Move on after (hours)" hint="Empty: never"><input type="number" min={1} max={720} value={form.auto_close_hours} onChange={(e) => set({ auto_close_hours: e.target.value })} /></Field>
        {form.auto_close_hours && (
          <Field label="Then move to *">
            <select required value={form.auto_target_status_name} onChange={(e) => set({ auto_target_status_name: e.target.value })}>
              <option value="" disabled>Select status...</option>
              {targets.map((s) => <option key={s.id} value={s.name}>{s.name}</option>)}
            </select>
          </Field>
        )}
      </div>
    </FormModal>
  );
};

export interface PermissionRow {
  id: string;
  key: string;
  category: string;
  description: string;
}

/** Creates a role, or shows and edits the given one. */
export const RoleModal: React.FC<{ role?: RoleRow; permissions: PermissionRow[]; onClose: () => void; onSaved: () => Promise<void> }> = ({
  role,
  permissions,
  onClose,
  onSaved,
}) => {
  const { submit, submitting, error } = useSubmit();
  const { choices } = useOptions();
  const [form, setForm] = useState({
    slug: role?.slug ?? '',
    name: role?.name ?? '',
    description: role?.description ?? '',
    dashboard_archetype: role?.dashboard_archetype ?? '',
    ticket_form_mode: role?.ticket_form_mode ?? '',
    hierarchy_rank: role ? String(role.hierarchy_rank) : '',
    is_active: role?.is_active ?? true,
    permission_keys: role?.permissions ?? [],
  });
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });
  const readOnly = Boolean(role && !role.can_manage);
  const groups = [...new Set(permissions.map((p) => p.category))];

  const save = () =>
    submit(async () => {
      const { slug, is_active, ...shared } = form;
      const body = { ...shared, name: form.name.trim(), description: form.description.trim() || null, hierarchy_rank: Number(form.hierarchy_rank) };
      await apiFetch(role ? `/rbac/roles/${role.id}` : '/rbac/roles', {
        method: role ? 'PATCH' : 'POST',
        body: JSON.stringify(role ? { ...body, is_active } : { ...body, slug: slug.trim() }),
      });
      await onSaved();
    });

  const togglePermission = (key: string) =>
    set({
      permission_keys: form.permission_keys.includes(key)
        ? form.permission_keys.filter((k) => k !== key)
        : [...form.permission_keys, key],
    });

  return (
    <FormModal
      title={role ? `${readOnly ? 'View' : 'Edit'} ${role.name}` : 'Create Role'}
      submitLabel={role ? 'Save Changes' : 'Create Role'}
      onClose={onClose}
      onSubmit={save}
      submitting={submitting}
      error={error}
      readOnly={readOnly}
      maxWidth="720px"
    >
      <div className="ops-form-grid">
        <Field label="Name *"><input required minLength={2} maxLength={120} value={form.name} onChange={(e) => set({ name: e.target.value })} /></Field>
        <Field label="Identifier *" hint={role ? 'Cannot be changed' : 'Lowercase, e.g. qa_lead'}>
          <input required minLength={2} maxLength={64} disabled={Boolean(role)} value={form.slug} onChange={(e) => set({ slug: e.target.value })} />
        </Field>
        <Field label="Dashboard *">
          <select required value={form.dashboard_archetype} onChange={(e) => set({ dashboard_archetype: e.target.value })}>
            <option value="" disabled>Select dashboard...</option>
            {choices('archetypes').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
        </Field>
        <Field label="Ticket form *">
          <select required value={form.ticket_form_mode} onChange={(e) => set({ ticket_form_mode: e.target.value })}>
            <option value="" disabled>Select form...</option>
            {choices('archetypes').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
        </Field>
        <Field label="Rank *" hint="Must be lower than your own">
          <input type="number" required min={1} max={99} value={form.hierarchy_rank} onChange={(e) => set({ hierarchy_rank: e.target.value })} />
        </Field>
      </div>
      <Field label="Description"><input value={form.description} onChange={(e) => set({ description: e.target.value })} /></Field>
      {role && <CheckField label="Role is active" checked={form.is_active} onChange={(is_active) => set({ is_active })} />}
      <div style={{ maxHeight: '280px', overflowY: 'auto', padding: '10px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)' }}>
        <div style={{ fontWeight: 600, marginBottom: '8px' }}>Permissions ({form.permission_keys.length})</div>
        {groups.map((group) => (
          <div key={group} style={{ marginBottom: '10px' }}>
            <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--text-subtle)', marginBottom: '4px' }}>{group}</div>
            <div className="ops-form-grid" style={{ gap: '6px' }}>
              {permissions.filter((p) => p.category === group).map((p) => (
                <CheckField key={p.key} label={p.description || p.key} checked={form.permission_keys.includes(p.key)} onChange={() => togglePermission(p.key)} />
              ))}
            </div>
          </div>
        ))}
      </div>
    </FormModal>
  );
};

export interface MailboxProvider {
  key: string;
  label: string;
  polled: boolean;
  help: string;
  fields: Array<{ name: string; label: string; secret: boolean; required: boolean; default: string; pattern: string; help: string }>;
}

export interface MailboxRow {
  id: string;
  project_id: string | null;
  provider: string;
  provider_label: string;
  is_polled: boolean;
  mailbox_address: string;
  polling_interval_seconds: number;
  is_active: boolean;
  connection: Record<string, string>;
  has_credentials: boolean;
  last_sync_at: string | null;
  last_success_at: string | null;
  last_sync_status: string;
  sync_status_label: string;
  last_sync_count: number;
  last_error: string | null;
  sync_pending: boolean;
}

/** Connects a mailbox, or edits the given one. The fields come from the server's provider list. */
export const MailboxModal: React.FC<{
  mailbox?: MailboxRow;
  providers: MailboxProvider[];
  defaultInterval: number;
  pollingEnabled: boolean;
  projects: Array<{ id: string; code: string; name: string }>;
  onClose: () => void;
  onSaved: () => Promise<void>;
}> = ({ mailbox, providers, defaultInterval, pollingEnabled, projects, onClose, onSaved }) => {
  const { submit, submitting, error } = useSubmit();
  const [address, setAddress] = useState(mailbox?.mailbox_address ?? '');
  const [providerKey, setProviderKey] = useState(mailbox?.provider ?? '');
  const [projectId, setProjectId] = useState(mailbox?.project_id ?? '');
  const [interval, setInterval] = useState(String(mailbox?.polling_interval_seconds ?? defaultInterval));
  const [isActive, setIsActive] = useState(mailbox?.is_active ?? true);
  // Only what was typed; everything else falls back to the stored or default value
  const [typed, setTyped] = useState<Record<string, string>>({});

  const provider = providers.find((p) => p.key === providerKey);
  const stored = provider && provider.key === mailbox?.provider ? mailbox : undefined;
  const valueOf = (f: MailboxProvider['fields'][number]) =>
    typed[f.name] ?? (f.secret ? '' : stored?.connection[f.name] ?? f.default);

  const save = () =>
    submit(async () => {
      await apiFetch('/notifications/mailboxes', {
        method: 'POST',
        body: JSON.stringify({
          mailbox_address: address.trim(),
          provider: providerKey,
          project_id: projectId || null,
          polling_interval_seconds: Number(interval),
          is_active: isActive,
          connection: Object.fromEntries((provider?.fields ?? []).map((f) => [f.name, valueOf(f)])),
        }),
      });
      await onSaved();
    });

  return (
    <FormModal title={mailbox ? `Edit ${mailbox.mailbox_address}` : 'Connect Mailbox'} submitLabel={mailbox ? 'Save Changes' : 'Connect'} onClose={onClose} onSubmit={save} submitting={submitting} error={error}>
      <Field label="Mailbox address *">
        <input type="email" required disabled={Boolean(mailbox)} value={address} onChange={(e) => setAddress(e.target.value)} />
      </Field>
      <div className="ops-form-grid">
        <Field label="Provider *">
          <select required value={providerKey} onChange={(e) => { setProviderKey(e.target.value); setTyped({}); }}>
            <option value="" disabled>Select provider...</option>
            {providers.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
          </select>
        </Field>
        <Field label="Project for new tickets" hint="Empty: taken from the subject or the default rules">
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
            <option value="">Decide per email</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.code})</option>)}
          </select>
        </Field>
      </div>
      {provider?.help && <p style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>{provider.help}</p>}
      {provider?.polled && !pollingEnabled && <FormError message="Mailbox polling is switched off on this server, so this mailbox will not be read." />}
      {provider && (
        <div className="ops-form-grid">
          {provider.fields.map((f) => {
            const keepsStored = f.secret && stored?.has_credentials;
            return (
              <Field key={f.name} label={`${f.label}${f.required ? ' *' : ''}`} hint={keepsStored ? 'Stored. Leave empty to keep it' : f.help || undefined}>
                <input
                  type={f.secret ? 'password' : 'text'}
                  autoComplete={f.secret ? 'new-password' : 'off'}
                  required={f.required && !keepsStored}
                  pattern={f.pattern || undefined}
                  value={valueOf(f)}
                  onChange={(e) => setTyped({ ...typed, [f.name]: e.target.value })}
                />
              </Field>
            );
          })}
          {provider.polled && (
            <Field label="Check every (seconds) *">
              <input type="number" required value={interval} onChange={(e) => setInterval(e.target.value)} />
            </Field>
          )}
        </div>
      )}
      <CheckField label="Mailbox is active" checked={isActive} onChange={setIsActive} />
    </FormModal>
  );
};
