import React, { useState } from 'react';
import { CLIENT_TEXT_HINT } from '../lib/access';
import { apiFetch, ProjectItem, SpaceType } from '../lib/api';
import { useOptions } from '../lib/options';
import { useSubmit } from '../lib/useSubmit';
import { AdvancedOptions, Field, FormModal } from './Modal';

const splitList = (value: string) => value.split(',').map((s) => s.trim()).filter(Boolean);

/** Creates a project, or edits the given one. */
export const ProjectFormModal: React.FC<{ project?: ProjectItem; onClose: () => void; onSaved: () => Promise<void> }> = ({ project, onClose, onSaved }) => {
  const { submit, submitting, error } = useSubmit();
  const { choices } = useOptions();
  const [form, setForm] = useState({
    code: project?.code ?? '',
    name: project?.name ?? '',
    space_type: (project?.space_type ?? '') as SpaceType | '',
    client_org_name: project?.client_org_name ?? '',
    description: project?.description ?? '',
    health_summary: project?.health_summary ?? '',
    status: project?.status ?? '',
    modules: '',
    categories: '',
  });
  const bind = (key: keyof typeof form) => ({
    value: form[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setForm({ ...form, [key]: e.target.value }),
  });
  const isExternal = form.space_type === 'external';

  const save = () =>
    submit(async () => {
      const shared = {
        name: form.name.trim(),
        client_org_name: isExternal ? form.client_org_name.trim() || null : null,
        description: form.description.trim() || null,
        health_summary: form.health_summary.trim() || null,
      };
      if (project) {
        await apiFetch(`/projects/${project.id}`, { method: 'PATCH', body: JSON.stringify({ ...shared, status: form.status }) });
      } else {
        await apiFetch('/projects', {
          method: 'POST',
          body: JSON.stringify({
            ...shared,
            code: form.code,
            space_type: form.space_type,
            initial_modules: splitList(form.modules),
            initial_categories: splitList(form.categories),
          }),
        });
      }
      await onSaved();
    });

  return (
    <FormModal title={project ? `Edit ${project.name}` : 'Create New Project'} submitLabel={project ? 'Save Changes' : 'Create Project'} onClose={onClose} onSubmit={save} submitting={submitting} error={error}>
      <div className="ops-form-grid">
        <Field label="Code *" hint={project ? 'Part of every ticket number, so it stays' : 'Short prefix for ticket numbers, e.g. WEB'}>
          <input required minLength={2} maxLength={20} disabled={Boolean(project)} {...bind('code')} />
        </Field>
        <Field label="Project name *"><input required minLength={2} maxLength={140} {...bind('name')} /></Field>
        <Field label="Project visibility *">
          <select required disabled={Boolean(project)} {...bind('space_type')}>
            <option value="" disabled>-- Choose who it is for --</option>
            {choices('space_types').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
        </Field>
        {isExternal && <Field label="Client organization"><input maxLength={140} {...bind('client_org_name')} /></Field>}
        {project && (
          <Field label="Status *">
            <select required {...bind('status')}>
              {choices('project_statuses').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </select>
          </Field>
        )}
      </div>
      <AdvancedOptions title="Optional details" defaultOpen={Boolean(project)}>
      <Field label="Description"><textarea rows={2} {...bind('description')} /></Field>
      <Field label={isExternal ? 'Status text for the client' : 'Status text'} hint={isExternal ? CLIENT_TEXT_HINT : undefined}><textarea rows={2} {...bind('health_summary')} /></Field>
      {!project && (
        <>
          <Field label="Modules" hint="Separate with commas"><input {...bind('modules')} /></Field>
          <Field label="Categories" hint="Separate with commas. A standard set is created when left empty"><input {...bind('categories')} /></Field>
        </>
      )}
      </AdvancedOptions>
    </FormModal>
  );
};
