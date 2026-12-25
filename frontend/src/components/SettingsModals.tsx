import React, { useState } from 'react';
import { apiFetch, StatusTone, WorkflowStatusItem } from '../lib/api';
import { useOptions } from '../lib/options';
import { RoleRow } from '../lib/people';
import { useSubmit } from '../lib/useSubmit';
import { FormError } from './Feedback';
import { AdvancedOptions, CheckField, Field, FormModal } from './Modal';
import { PermissionPicker, PermissionRow } from './PermissionPicker';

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
    tone: (status?.tone ?? '') as StatusTone | '',
    is_closed: status?.is_closed ?? false,
    is_aging: status?.is_aging ?? true,
    requires_remarks: status?.requires_remarks ?? false,
    requires_deadline: status?.requires_deadline ?? false,
    auto_close_hours: status?.auto_close_hours ? String(status.auto_close_hours) : '',
    auto_target_status_name: status?.auto_target_status_name ?? '',
  });
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });
  const { choices } = useOptions();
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
        <Field label="Color *">
          <select required value={form.tone} onChange={(e) => set({ tone: e.target.value as StatusTone })}>
            <option value="" disabled>-- Choose a color --</option>
            {choices('status_tones').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
        </Field>
      </div>
      <Field label="Description"><input value={form.description} onChange={(e) => set({ description: e.target.value })} /></Field>
      <div className="ops-form-grid">
        <CheckField label="Ticket is closed" checked={form.is_closed} onChange={(is_closed) => set({ is_closed })} />
        <CheckField label="Keep counting how long the ticket is open" checked={form.is_aging} onChange={(is_aging) => set({ is_aging })} />
        <CheckField label="Requires remarks" checked={form.requires_remarks} onChange={(requires_remarks) => set({ requires_remarks })} />
        <CheckField label="Requires a deadline" checked={form.requires_deadline} onChange={(requires_deadline) => set({ requires_deadline })} />
      </div>
      <AdvancedOptions defaultOpen={Boolean(status?.auto_close_hours)}>
      <div className="ops-form-grid">
        <Field label="Position in lists *"><input type="number" required value={form.sort_order} onChange={(e) => set({ sort_order: e.target.value })} /></Field>
        <Field label="Move on after (hours)" hint="Leave empty to never move on by itself"><input type="number" min={1} max={720} value={form.auto_close_hours} onChange={(e) => set({ auto_close_hours: e.target.value })} /></Field>
        {form.auto_close_hours && (
          <Field label="Then move to *">
            <select required value={form.auto_target_status_name} onChange={(e) => set({ auto_target_status_name: e.target.value })}>
              <option value="" disabled>Select status...</option>
              {targets.map((s) => <option key={s.id} value={s.name}>{s.name}</option>)}
            </select>
          </Field>
        )}
      </div>
      </AdvancedOptions>
    </FormModal>
  );
};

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
  const fixedRank = role?.slug === 'super_admin'; // always the highest

  const save = () =>
    submit(async () => {
      const { slug, is_active, ...shared } = form;
      const body = { ...shared, ticket_form_mode: form.ticket_form_mode || form.dashboard_archetype, name: form.name.trim(), description: form.description.trim() || null, hierarchy_rank: fixedRank ? undefined : Number(form.hierarchy_rank) };
      await apiFetch(role ? `/rbac/roles/${role.id}` : '/rbac/roles', {
        method: role ? 'PATCH' : 'POST',
        body: JSON.stringify(role ? { ...body, is_active } : { ...body, slug: slug.trim() || form.name.trim().slice(0, 64) }),
      });
      await onSaved();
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
        <Field label="Account type *">
          <select required value={form.dashboard_archetype} onChange={(e) => set({ dashboard_archetype: e.target.value })}>
            <option value="" disabled>-- Choose an account type --</option>
            {choices('archetypes').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
        </Field>
        <Field label="Access level *" hint="1 to 99. A higher level can manage lower levels. Must be below your own">
          <input type="number" required min={1} max={fixedRank ? undefined : 99} disabled={fixedRank} value={form.hierarchy_rank} onChange={(e) => set({ hierarchy_rank: e.target.value })} />
        </Field>
      </div>
      <Field label="Description"><input value={form.description} onChange={(e) => set({ description: e.target.value })} /></Field>
      <AdvancedOptions>
        <div className="ops-form-grid">
          <Field label="Identifier" hint={role ? 'Cannot be changed' : 'Technical name. Made from the role name when left empty'}>
            <input minLength={2} maxLength={64} disabled={Boolean(role)} value={form.slug} onChange={(e) => set({ slug: e.target.value })} />
          </Field>
          <Field label="Ticket form">
            <select value={form.ticket_form_mode} onChange={(e) => set({ ticket_form_mode: e.target.value })}>
              <option value="">Same as the account type</option>
              {choices('archetypes').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </select>
          </Field>
        </div>
      </AdvancedOptions>
      {role && <CheckField label="Role is active" checked={form.is_active} onChange={(is_active) => set({ is_active })} />}
      <PermissionPicker title="What people with this role can do" permissions={permissions} value={form.permission_keys} onChange={(permission_keys) => set({ permission_keys })} />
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
    <FormModal title={mailbox ? `Edit ${mailbox.mailbox_address}` : 'Connect Email Inbox'} submitLabel={mailbox ? 'Save Changes' : 'Connect'} onClose={onClose} onSubmit={save} submitting={submitting} error={error}>
      <Field label="Email address *">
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
      {provider?.polled && !pollingEnabled && <FormError message="Checking inboxes is switched off on this server, so this inbox will not be read." />}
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
        </div>
      )}
      {provider?.polled && (
        <AdvancedOptions>
          <Field label="Check every (seconds) *">
              <input type="number" required value={interval} onChange={(e) => setInterval(e.target.value)} />
            </Field>
        </AdvancedOptions>
      )}
      <CheckField label="Inbox is active" checked={isActive} onChange={setIsActive} />
    </FormModal>
  );
};
