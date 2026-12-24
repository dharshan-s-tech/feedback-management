import React, { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { X, Plus, Paperclip, Mic, Square } from 'lucide-react';
import { apiFetch, ProjectItem, Severity } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useOptions } from '../lib/options';
import { personLabel } from '../lib/people';
import { refreshTicketData } from '../lib/refresh';
import { formatMinutes, SlaTimers } from '../lib/sla';
import { FormError } from './Feedback';
import { CheckField } from './Modal';
import { DurationInput } from './SlaControls';
import { useSlideReveal } from '../lib/motion';
import { useDialog } from '../lib/useDialog';

interface TicketSchemaResponse {
  project: { id: string; code: string; name: string };
  form_mode: 'admin' | 'business_support' | 'developer' | 'client';
  capabilities: {
    can_set_bs_brief: boolean;
    can_assign_owner: boolean;
    can_mark_internal_only: boolean;
    can_set_deadline: boolean;
    can_set_sla: boolean;
  };
  sla_minutes: SlaTimers | null;
  modules: Array<{ id: string; name: string; visibility: string; description?: string; detail_label?: string | null }>;
  categories: Array<{ id: string; name: string; visibility: string; default_severity: Severity }>;
  severities: Severity[];
  assignable_teams: Array<{ id: string; name: string; team_type: string }>;
  assignable_users: Array<{ id: string; name: string; username?: string | null; email: string; role: string }>;
}

interface DynamicTicketModalProps {
  defaultProjectId?: string;
  onClose: () => void;
  onCreated?: (ticketNumber: string) => void;
}

const NO_PROJECTS: ProjectItem[] = [];

export const DynamicTicketModal: React.FC<DynamicTicketModalProps> = ({
  defaultProjectId,
  onClose,
  onCreated,
}) => {
  const modalRef = useDialog(onClose);
  const queryClient = useQueryClient();

  const { user } = useAuth();
  const { labelOf } = useOptions();
  const isClient = user?.role.dashboard_archetype === 'client';

  const { data: projectsRes, isLoading: projectsLoading, error: projectsError } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });
  const projects = projectsRes?.data ?? NO_PROJECTS;

  const [projectId, setProjectId] = useState(defaultProjectId || '');
  const [moduleId, setModuleId] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [severity, setSeverity] = useState<Severity | ''>('');
  const [subject, setSubject] = useState('');
  const [description, setDescription] = useState('');
  const [bsBrief, setBsBrief] = useState('');
  const [isClientVisible, setIsClientVisible] = useState(true);
  const [deadlineDate, setDeadlineDate] = useState('');
  const [assignedTeamId, setAssignedTeamId] = useState('');
  const [actionOwnerId, setActionOwnerId] = useState('');
  const [slaEnabled, setSlaEnabled] = useState(false);
  const [slaMinutes, setSlaMinutes] = useState<number | null>(null);
  const [moduleDetail, setModuleDetail] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [recording, setRecording] = useState(false);
  const [mediaRecorder, setMediaRecorder] = useState<MediaRecorder | null>(null);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  // Set once the ticket exists, so that retrying a failed upload never creates a second ticket
  const [created, setCreated] = useState<{ id: string; ticket_number: string } | null>(null);
  const micStream = useRef<MediaStream | null>(null);

  // Release the microphone when the modal closes during a recording
  useEffect(() => () => micStream.current?.getTracks().forEach((t) => t.stop()), []);

  useEffect(() => {
    if (!projectId && projects.length > 0) {
      setProjectId(projects[0].id);
    }
  }, [projects, projectId]);

  const { data: schema, isLoading: schemaLoading, error: schemaError } = useQuery({
    queryKey: ['ticket-schema', projectId],
    queryFn: () => apiFetch<TicketSchemaResponse>(`/projects/${projectId}/ticket-schema`),
    enabled: Boolean(projectId),
  });

  const schemaSectionRef = useSlideReveal(schema?.project.id);

  useEffect(() => {
    if (schema) {
      const initMod = schema.modules[0];
      const initCat = schema.categories[0];
      setModuleId(initMod?.id || '');
      setCategoryId(initCat?.id || '');
      setSeverity(initCat?.default_severity || '');
      setIsClientVisible(
        !(initMod?.visibility === 'internal_only' || initCat?.visibility === 'internal_only')
      );
      setModuleDetail('');
      setAssignedTeamId('');
      setActionOwnerId('');
      setSlaEnabled(false);
      setSlaMinutes(null);
    }
  }, [schema?.project.id]);

  const selectedModule = schema?.modules.find((m) => m.id === moduleId);
  const selectedCategory = schema?.categories.find((c) => c.id === categoryId);
  const detailLabel = selectedModule?.detail_label;
  const forcesInternalOnly =
    selectedModule?.visibility === 'internal_only' || selectedCategory?.visibility === 'internal_only';

  const handleModuleChange = (nextModId: string) => {
    setModuleId(nextModId);
    const nextMod = schema?.modules.find((m) => m.id === nextModId);
    const shouldHideFromClient =
      nextMod?.visibility === 'internal_only' || selectedCategory?.visibility === 'internal_only';
    setIsClientVisible(!shouldHideFromClient);
    setModuleDetail('');
  };

  const handleCategoryChange = (nextCatId: string) => {
    setCategoryId(nextCatId);
    const nextCat = schema?.categories.find((c) => c.id === nextCatId);
    if (nextCat?.default_severity) {
      setSeverity(nextCat.default_severity);
    }
    const shouldHideFromClient =
      selectedModule?.visibility === 'internal_only' || nextCat?.visibility === 'internal_only';
    setIsClientVisible(!shouldHideFromClient);
  };

  const toggleVoiceNote = async () => {
    if (recording && mediaRecorder) {
      mediaRecorder.stop();
      setRecording(false);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      micStream.current = stream;
      const chunks: BlobPart[] = [];
      const mr = new MediaRecorder(stream);
      mr.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunks.push(ev.data);
      };
      mr.onstop = () => {
        const blob = new Blob(chunks, { type: 'audio/webm' });
        const f = new File([blob], `voice_note_${Date.now()}.webm`, { type: 'audio/webm' });
        setFiles((prev) => [...prev, f]);
        stream.getTracks().forEach((t) => t.stop());
      };
      mr.start();
      setMediaRecorder(mr);
      setRecording(true);
    } catch {
      setError('Microphone permission unavailable in this browser');
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectId) return;
    setError('');
    setSubmitting(true);
    try {
      let ticket = created;
      if (!ticket) {
        const res = await apiFetch<{ ticket: { id: string; ticket_number: string } }>('/tickets', {
          method: 'POST',
          body: JSON.stringify({
            project_id: projectId,
            module_id: moduleId || null,
            category_id: categoryId || null,
            severity,
            subject,
            original_description: description,
            bs_translated_brief: schema?.capabilities.can_set_bs_brief && bsBrief.trim() ? bsBrief.trim() : null,
            is_client_visible: isClientVisible,
            deadline_date: deadlineDate || null,
            assigned_team_id: assignedTeamId || null,
            action_owner_id: actionOwnerId || null,
            sla_enabled: slaEnabled,
            sla_minutes: slaEnabled ? slaMinutes : null,
            custom_fields:
              detailLabel && moduleDetail.trim() ? { [detailLabel]: moduleDetail.trim() } : {},
          }),
        });
        ticket = res.ticket;
        setCreated(ticket);
      }

      const failed: File[] = [];
      let reason = '';
      for (const f of files) {
        const fd = new FormData();
        fd.append('ticket_id', ticket.id);
        fd.append('file', f);
        try {
          await apiFetch('/evidence/upload', { method: 'POST', body: fd });
        } catch (err: any) {
          failed.push(f);
          reason = `${f.name}: ${err.message}`;
        }
      }

      await refreshTicketData(queryClient);
      if (failed.length > 0) {
        setFiles(failed);
        setError(
          `Ticket #${ticket.ticket_number} was created, but ${failed.length} file(s) could not be attached (${reason}). Submit again to retry only the upload, choose another file, or close this window.`
        );
        return;
      }
      onCreated?.(ticket.ticket_number);
      onClose();
    } catch (err: any) {
      setError(err.message || 'Failed to submit ticket');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div
        ref={modalRef}
        role="dialog"
        tabIndex={-1}
        aria-modal="true"
        aria-label={isClient ? 'Submit Feedback' : 'Raise Ticket'}
        className="modal-content"
        onClick={(e) => e.stopPropagation()}
        style={{ maxWidth: '680px', padding: '24px', overflowY: 'auto' }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
          <div>
            <h2 style={{ fontSize: '18px', fontWeight: 700 }}>
              {isClient ? 'Submit Feedback' : 'Raise Ticket'}
            </h2>
            <p style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>Fields marked * are required.</p>
          </div>
          <button aria-label="Close" onClick={onClose} type="button" style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={18} />
          </button>
        </div>

        <div style={{ marginBottom: '14px' }}>
          <FormError message={error || projectsError?.message || schemaError?.message} />
          {(projectsLoading || schemaLoading) && <p style={{ fontSize: '12.5px', color: 'var(--text-subtle)' }}>Loading form...</p>}
          {projectsRes && projects.length === 0 && <p style={{ fontSize: '12.5px' }}>You are not assigned to any project yet.</p>}
        </div>

        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '14px', fontSize: '13px' }}>
          <label style={{ display: 'block' }}>
            <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Project *</span>
            <select
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
              style={{ width: '100%', height: '36px', padding: '0 10px' }}
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.space_type ? `[${p.space_type.toUpperCase()}] ` : ''}{p.name} ({p.code})
                </option>
              ))}
            </select>
          </label>

          {schema && (
            <div ref={schemaSectionRef} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '10px' }}>
                <label style={{ display: 'block' }}>
                  <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Module</span>
                  <select
                    value={moduleId}
                    onChange={(e) => handleModuleChange(e.target.value)}
                    style={{ width: '100%', height: '36px', padding: '0 8px' }}
                  >
                    <option value="">-- Select Module --</option>
                    {schema.modules.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name} {m.visibility === 'internal_only' ? '(Internal)' : ''}
                      </option>
                    ))}
                  </select>
                </label>

                <label style={{ display: 'block' }}>
                  <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Category</span>
                  <select
                    value={categoryId}
                    onChange={(e) => handleCategoryChange(e.target.value)}
                    style={{ width: '100%', height: '36px', padding: '0 8px' }}
                  >
                    <option value="">-- Select Category --</option>
                    {schema.categories.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name} {c.visibility === 'internal_only' ? '(Internal)' : ''}
                      </option>
                    ))}
                  </select>
                </label>

                <label style={{ display: 'block' }}>
                  <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Severity *</span>
                  <select
                    required
                    value={severity}
                    onChange={(e) => setSeverity(e.target.value as Severity)}
                    style={{ width: '100%', height: '36px', padding: '0 8px' }}
                  >
                    <option value="" disabled>Select severity...</option>
                    {schema.severities.map((sev) => (
                      <option key={sev} value={sev}>{labelOf('severities', sev)}</option>
                    ))}
                  </select>
                </label>
              </div>

              {schema.capabilities.can_set_sla && (
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
                  <CheckField label="Start an SLA timer" checked={slaEnabled} onChange={setSlaEnabled} />
                  {slaEnabled && (
                    <DurationInput label="SLA timer" minutes={slaMinutes} onChange={setSlaMinutes} placeholder={formatMinutes(schema.sla_minutes?.[severity])} />
                  )}
                </div>
              )}

              {detailLabel && (
                <label style={{ display: 'block' }}>
                  <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--primary)', display: 'block', marginBottom: '4px' }}>{detailLabel} *</span>
                  <input
                    type="text"
                    required
                    value={moduleDetail}
                    maxLength={500}
                    onChange={(e) => setModuleDetail(e.target.value)}
                    style={{ width: '100%', height: '36px', padding: '0 10px' }}
                  />
                </label>
              )}

              <label style={{ display: 'block' }}>
                <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Subject * (at least 3 characters)</span>
                <input
                  type="text"
                  required
                  minLength={3}
                  maxLength={240}
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  placeholder="Short, clear title"
                  style={{ width: '100%', height: '36px', padding: '0 10px' }}
                />
              </label>

              <label style={{ display: 'block' }}>
                <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Description *</span>
                <textarea
                  required
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Describe steps, observed behavior, and business impact..."
                  style={{ width: '100%', padding: '8px 10px', resize: 'vertical' }}
                />
              </label>

              {schema.capabilities.can_set_bs_brief && (
                <label style={{ display: 'block' }}>
                  <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--primary)', display: 'block', marginBottom: '4px' }}>Brief for the developers (optional)</span>
                  <textarea
                    rows={2}
                    value={bsBrief}
                    onChange={(e) => setBsBrief(e.target.value)}
                    placeholder="What needs to be built or fixed, in technical terms"
                    style={{ width: '100%', padding: '8px 10px', resize: 'vertical' }}
                  />
                </label>
              )}

              {(schema.capabilities.can_assign_owner || schema.capabilities.can_set_deadline) && (
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '10px' }}>
                  {schema.capabilities.can_assign_owner && (
                    <>
                      <label style={{ display: 'block' }}>
                        <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Assign Team</span>
                        <select
                          value={assignedTeamId}
                          onChange={(e) => setAssignedTeamId(e.target.value)}
                          style={{ width: '100%', height: '34px', padding: '0 8px' }}
                        >
                          <option value="">Module Default</option>
                          {schema.assignable_teams.map((t) => (
                            <option key={t.id} value={t.id}>
                              {t.name}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label style={{ display: 'block' }}>
                        <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Action Owner</span>
                        <select
                          value={actionOwnerId}
                          onChange={(e) => setActionOwnerId(e.target.value)}
                          style={{ width: '100%', height: '34px', padding: '0 8px' }}
                        >
                          <option value="">Module Default / Unassigned</option>
                          {schema.assignable_users.map((u) => (
                            <option key={u.id} value={u.id}>
                              {personLabel(u, u.role)}
                            </option>
                          ))}
                        </select>
                      </label>
                    </>
                  )}

                  {schema.capabilities.can_set_deadline && (
                    <label style={{ display: 'block' }}>
                      <span style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Deadline Date</span>
                      <input
                        type="date"
                        value={deadlineDate}
                        onChange={(e) => setDeadlineDate(e.target.value)}
                        style={{ width: '100%', height: '34px', padding: '0 8px' }}
                      />
                    </label>
                  )}
                </div>
              )}

              {schema.capabilities.can_mark_internal_only && (
                <div>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12.5px', color: 'var(--text-muted)', cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={isClientVisible}
                      onChange={(e) => setIsClientVisible(e.target.checked)}
                    />
                    <span>Visible to the client</span>
                  </label>
                  {forcesInternalOnly && !isClientVisible && (
                    <div style={{ fontSize: '11px', color: 'var(--primary)', marginTop: '3px', paddingLeft: '22px' }}>
                      Unchecked because the module or category is for staff only.
                    </div>
                  )}
                </div>
              )}

              {/* Evidence Attachments + Voice Memo */}
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                <label className="btn-secondary" style={{ cursor: 'pointer' }}>
                  <Paperclip size={14} />
                  <span>Attach Files</span>
                  <input
                    type="file"
                    multiple
                    hidden
                    onChange={(e) => {
                      const picked = Array.from(e.target.files || []);
                      e.target.value = ''; // so the same file can be picked again
                      setFiles((prev) => [...prev, ...picked]);
                    }}
                  />
                </label>
                <button type="button" onClick={toggleVoiceNote} className="btn-secondary">
                  {recording ? <Square size={14} color="var(--urgent-dot)" /> : <Mic size={14} />}
                  <span>{recording ? 'Stop Voice Note' : 'Record Voice Note'}</span>
                </button>
                {files.length > 0 && (
                  <span style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>
                    {files.length} file(s) queued ({files.map((f) => f.name).join(', ')})
                  </span>
                )}
              </div>
            </div>
          )}

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', marginTop: '8px' }}>
            <button type="button" onClick={onClose} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={submitting || !schema} className="btn-primary">
              <Plus size={14} />
              <span>{submitting ? 'Submitting...' : isClient ? 'Submit Feedback' : 'Submit Ticket'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
