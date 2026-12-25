import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { apiFetch, ProjectCategoryItem, ProjectModuleItem } from '../lib/api';
import { useOptions } from '../lib/options';
import { personLabel, TeamRow, UserRow } from '../lib/people';
import { useSubmit } from '../lib/useSubmit';
import { Field, FormModal } from './Modal';

type Target =
  | { kind: 'modules'; item?: ProjectModuleItem }
  | { kind: 'categories'; item?: ProjectCategoryItem };

/** Keeps a stored choice visible that can no longer be picked. */
const Missing: React.FC<{ id: string; rows: Array<{ id: string }>; name: string }> = ({ id, rows, name }) =>
  id && !rows.some((r) => r.id === id) ? <option value={id}>{name} (inactive)</option> : null;

/** Creates or edits a project module or category. */
export const TaxonomyModal: React.FC<{ projectId: string; target: Target; onClose: () => void; onSaved: () => Promise<void> }> = ({
  projectId,
  target,
  onClose,
  onSaved,
}) => {
  const { submit, submitting, error } = useSubmit();
  const { choices } = useOptions();
  const { item } = target;
  const isModule = target.kind === 'modules';
  const module = isModule ? target.item : undefined;
  const [form, setForm] = useState({
    name: item?.name ?? '',
    description: item?.description ?? '',
    visibility: item?.visibility ?? '',
    default_severity: target.kind === 'categories' ? target.item?.default_severity ?? '' : '',
    default_team_id: module?.default_team_id ?? '',
    default_assignee_id: module?.default_assignee_id ?? '',
    detail_label: module?.detail_label ?? '',
  });
  const bind = (key: keyof typeof form) => ({
    value: form[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [key]: e.target.value }),
  });

  const teams = useQuery({ queryKey: ['rbac-teams'], queryFn: () => apiFetch<{ data: TeamRow[] }>('/rbac/teams'), enabled: isModule });
  const users = useQuery({ queryKey: ['rbac-users', 'active'], queryFn: () => apiFetch<{ data: UserRow[] }>('/rbac/users'), enabled: isModule });
  const staff = (users.data?.data || []).filter((u) => u.role.dashboard_archetype !== 'client');

  const save = () =>
    submit(async () => {
      const shared = { name: form.name.trim(), description: form.description.trim() || null, visibility: form.visibility };
      const extra = isModule
        ? {
            // Only when changed: the stored ones may have left, which must not block a rename
            ...(form.default_team_id !== (module?.default_team_id ?? '') && { default_team_id: form.default_team_id || null }),
            ...(form.default_assignee_id !== (module?.default_assignee_id ?? '') && { default_assignee_id: form.default_assignee_id || null }),
            detail_label: form.detail_label.trim() || null,
          }
        : { default_severity: form.default_severity };
      await apiFetch(`/projects/${projectId}/${target.kind}${item ? `/${item.id}` : ''}`, {
        method: item ? 'PATCH' : 'POST',
        body: JSON.stringify({ ...shared, ...extra }),
      });
      await onSaved();
    });

  const noun = isModule ? 'Module' : 'Category';
  return (
    <FormModal title={item ? `Edit ${item.name}` : `Add ${noun}`} submitLabel={item ? 'Save Changes' : `Add ${noun}`} onClose={onClose} onSubmit={save} submitting={submitting} error={error}>
      <Field label="Name *"><input required minLength={2} maxLength={120} {...bind('name')} /></Field>
      <Field label="Description"><input {...bind('description')} /></Field>
      <div className="ops-form-grid">
        <Field label="Visible to *">
          <select required {...bind('visibility')}>
            <option value="" disabled>Select visibility...</option>
            {choices('taxonomy_visibilities').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
        </Field>
        {isModule ? (
          <>
            <Field label="Default team">
              <select {...bind('default_team_id')}>
                <option value="">None</option>
                {teams.data && <Missing id={form.default_team_id} rows={teams.data.data} name="Former team" />}
                {(teams.data?.data || []).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
            </Field>
            <Field label="Default assignee">
              <select {...bind('default_assignee_id')}>
                <option value="">None</option>
                {users.data && <Missing id={form.default_assignee_id} rows={staff} name="Former colleague" />}
                {staff.map((u) => <option key={u.id} value={u.id}>{personLabel(u, u.role.name)}</option>)}
              </select>
            </Field>
            <Field label="Extra ticket field" hint="Asked on every ticket of this module, e.g. Affected office">
              <input maxLength={80} {...bind('detail_label')} />
            </Field>
          </>
        ) : (
          <Field label="Default priority *">
            <select required {...bind('default_severity')}>
              <option value="" disabled>Select priority...</option>
              {choices('severities').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </select>
          </Field>
        )}
      </div>
    </FormModal>
  );
};
