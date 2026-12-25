import React, { useState } from 'react';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  BarChart3,
  Filter,
  Search,
  Columns3,
  Kanban,
  Calendar,
  CheckSquare,
  ArrowUp,
  ArrowDown,
  ArrowUpDown,
  Trash2,
  Clock,
  X,
} from 'lucide-react';
import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiFetch, ProjectItem, TicketRow, WorkflowStatusItem } from '../lib/api';
import { useLocation, useSearchParams } from 'react-router-dom';
import { DownloadButton, FormError, QueryCard, StatusBadge, TableNote } from '../components/Feedback';
import { Field, Modal } from '../components/Modal';
import { TicketBoard } from '../components/TicketBoard';
import { SlaAlerts, SlaBadge, SlaTimersModal } from '../components/SlaControls';
import { Pager } from '../components/ListControls';
import { fieldNames, PAGE_NAMES, TICKET_SEARCH_ID } from '../lib/access';
import { dayLabel, statusLabel } from '../lib/text';
import { useConfirm } from '../lib/confirm';
import { useOptions } from '../lib/options';
import { personLabel, UserRow } from '../lib/people';
import { refreshTicketData } from '../lib/refresh';
import { rowProps } from '../lib/rowProps';
import { useDebounced } from '../lib/useDebounced';
import { useSubmit } from '../lib/useSubmit';
import { useAuth } from '../context/AuthContext';
import { useSlideReveal, useStaggerEntrance } from '../lib/motion';

interface FeedbackWorkspacePageProps {
  onSelectTicket: (id: string) => void;
  /** Shows only this project, as part of its page. */
  lockedProjectId?: string;
}

const ALL_COLUMNS = [
  { key: 'serial', label: 'ID' },
  { key: 'project', label: 'Project' },
  { key: 'module', label: 'Module' },
  { key: 'category', label: 'Category' },
  { key: 'date', label: 'Date' },
  { key: 'severity', label: 'Severity' },
  { key: 'raised_by', label: 'Raised By' },
  { key: 'description', label: 'Description' },
  { key: 'status', label: 'Status' },
  { key: 'deadline', label: 'Deadline' },
  { key: 'owner', label: 'Action Owner & Emails' },
];
const STAFF_COLUMNS = ['owner', 'raised_by'];
// Hidden until chosen under Columns, so that the status fits on a laptop screen
const EXTRA_COLUMNS = { client: ['deadline'], staff: ['category', 'date', 'raised_by', 'deadline'] };

const CHART_COLORS = ['primary', 'high-dot', 'resolved-dot', 'urgent-dot', 'low-dot', 'text-subtle'].map((name) => `var(--${name})`);

const SEVERITY_COLORS: Record<string, string> = { critical: 'var(--urgent-dot)', high: 'var(--high-dot)', medium: 'var(--primary)', low: 'var(--low-dot)' };

const TOOLTIP_COLORS = {
  contentStyle: { backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-subtle)' },
  itemStyle: { color: 'var(--text-main)' },
};

const NO_FILTERS = {
  project_id: '',
  space_type: '',
  module_id: '',
  severity: '',
  status_id: '',
  source: '',
  raised_by: '',
  date_from: '',
  date_to: '',
  search: '',
  only_mine: '',
  assigned_to_me: '',
  is_closed: '',
  only_blocked: '',
  needs_review: '',
  sla_breached: '',
};

const STAFF_CHECKS = [
  { key: 'only_blocked', label: 'Blocked' },
  { key: 'needs_review', label: 'Under review' },
  { key: 'sla_breached', label: 'Past the time limit' },
] as const;

export const FeedbackWorkspacePage: React.FC<FeedbackWorkspacePageProps> = ({
  onSelectTicket,
  lockedProjectId = '',
}) => {
  const { user, hasPermission, refreshUser } = useAuth();
  const confirm = useConfirm();
  const { choices, labelOf } = useOptions();
  const queryClient = useQueryClient();
  const isClient = user?.role.dashboard_archetype === 'client';

  const canBulkEdit = !isClient && ['ticket:triage', 'ticket:update_dev_status', 'ticket:assign'].some(hasPermission);
  const canWriteNotes = hasPermission('meeting:manage');
  const canUseNotes = !isClient;
  const canSelect = canBulkEdit || canWriteNotes;

  const [searchParams] = useSearchParams();
  const { state: linkState } = useLocation();
  const [filters, setFilters] = useState(() => {
    // Links from the dashboards open the list with some filters already set
    const linked = lockedProjectId ? [] : [...searchParams].filter(([key]) => key in NO_FILTERS);
    return { ...NO_FILTERS, ...Object.fromEntries(linked), ...(lockedProjectId && { project_id: lockedProjectId }) };
  });
  const { project_id: projectId } = filters;
  // A new filter starts at the first page, otherwise the list can look empty
  const changeFilters = (patch: Partial<typeof filters>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
    setPage(1);
  };
  const settled = useDebounced(filters);
  const [sortBy, setSortBy] = useState<string>('serial_no');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [showBoard, setShowBoard] = useState(false);

  const [showCharts, setShowCharts] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [showColumnsMenu, setShowColumnsMenu] = useState(false);
  const [showTimers, setShowTimers] = useState(false);
  const [showMeetingModal, setShowMeetingModal] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkOwnerId, setBulkOwnerId] = useState('');
  const [bulkStatusId, setBulkStatusId] = useState('');
  const [bulkDeadline, setBulkDeadline] = useState('');
  const [bulkRemarks, setBulkRemarks] = useState('');

  const bulk = useSubmit();
  const meeting = useSubmit();

  // Meeting note form
  const [mnProjectId, setMnProjectId] = useState('');
  const [mnTitle, setMnTitle] = useState('');
  const [mnAttendees, setMnAttendees] = useState('');
  const [mnSummary, setMnSummary] = useState('');

  const names = fieldNames(isClient);
  const columns = ALL_COLUMNS.filter((c) => !isClient || !STAFF_COLUMNS.includes(c.key)).map((c) =>
    c.key === 'module' || c.key === 'severity' ? { ...c, label: names[c.key] } : c
  );
  const [chosenCols, setChosenCols] = useState<string[]>(
    user?.preferences?.column_filters?.feedback || columns.map((c) => c.key).filter((key) => !EXTRA_COLUMNS[isClient ? 'client' : 'staff'].includes(key))
  );
  const visibleCols = columns.map((c) => c.key).filter((key) => chosenCols.includes(key));

  const bulkBarRef = useSlideReveal(selectedIds.length > 0);
  const headerRef = useStaggerEntrance('.fb-anim', []);

  const { data: projectsRes } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });
  const projects = projectsRes?.data || [];
  const project = projects.find((p) => p.id === projectId);

  const { data: statusesRes } = useQuery({
    queryKey: ['statuses', projectId],
    queryFn: () =>
      apiFetch<{ data: WorkflowStatusItem[] }>(projectId ? `/statuses?project_id=${projectId}` : '/statuses'),
  });
  const statuses = statusesRes?.data || [];

  const { data: modulesRes } = useQuery({
    queryKey: ['modules', projectId],
    queryFn: () => apiFetch<{ data: Array<{ id: string; name: string }> }>(`/projects/${projectId}/modules`),
    enabled: Boolean(projectId),
  });
  const modules = modulesRes?.data || [];

  const { data: usersRes } = useQuery({
    queryKey: ['rbac-users', 'active'],
    queryFn: () => apiFetch<{ data: UserRow[] }>('/rbac/users'),
    enabled: canBulkEdit,
  });
  // The same rule as on the server: everybody, or else yourself and the people who report to you
  const canAssignAnyone = hasPermission('ticket:triage') || hasPermission('ticket:assign');
  const staffUsers = (usersRes?.data || []).filter(
    (u) =>
      u.role.dashboard_archetype !== 'client' &&
      (canAssignAnyone || u.id === user?.id || (hasPermission('ticket:assign_juniors') && u.reports_to_id === user?.id))
  );
  const canBulkStatus = hasPermission('ticket:triage') || hasPermission('ticket:update_dev_status');

  const queryString = new URLSearchParams([
    ...Object.entries(settled).filter(([, value]) => value),
    ['sort_by', sortBy],
    ['sort_dir', sortDir],
    ['page', String(page)],
    ['page_size', String(pageSize)],
  ]).toString();

  const ticketsQuery = useQuery({
    queryKey: ['tickets', queryString],
    queryFn: () => apiFetch<{ data: TicketRow[]; total: number }>(`/tickets?${queryString}`),
    placeholderData: keepPreviousData,
  });
  const ticketsRes = ticketsQuery.data;
  const tickets = ticketsRes?.data || [];
  const total = ticketsRes?.total || 0;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  // The last page can disappear, e.g. after closing or deleting its tickets
  if (ticketsRes && !ticketsQuery.isPlaceholderData && page > totalPages) setPage(totalPages);

  const chartsQuery = useQuery({
    queryKey: ['survey-charts', queryString],
    queryFn: () =>
      apiFetch<{
        total: number;
        by_module: Array<{ name: string; count: number }>;
        by_severity: Array<{ name: string; count: number }>;
        by_status: Array<{ name: string; count: number }>;
      }>(`/tickets/survey-charts?${queryString}`),
    enabled: showCharts,
  });

  const chartsRes = chartsQuery.data;
  const severities = (chartsRes?.by_severity || []).filter((row) => row.count > 0);

  const meetingProjectId = mnProjectId;
  const meetingsQuery = useQuery({
    queryKey: ['meeting-notes', meetingProjectId],
    queryFn: () =>
      apiFetch<{ data: Array<{ id: string; title: string; meeting_date: string; summary: string; attendees: string[] }> }>(
        `/projects/${meetingProjectId}/meeting-notes`
      ),
    enabled: showMeetingModal && Boolean(meetingProjectId),
  });

  const toggleCol = async (key: string) => {
    const next = visibleCols.includes(key) ? visibleCols.filter((c) => c !== key) : [...visibleCols, key];
    setChosenCols(next);
    await apiFetch('/auth/preferences', {
      method: 'PATCH',
      body: JSON.stringify({ column_filters: { feedback: next } }),
    })
      .then(refreshUser) // or the old choice comes back with the next visit of this page
      .catch(() => {});
  };

  // The filters inside the panel, so that nobody forgets one while it is closed
  const chips = [
    { key: 'module_id', label: modules.find((m) => m.id === filters.module_id)?.name ?? names.module },
    { key: 'severity', label: `${names.severity}: ${labelOf('severities', filters.severity)}` },
    { key: 'is_closed', label: filters.is_closed === 'true' ? 'Only closed' : 'Only open' },
    { key: 'assigned_to_me', label: 'Assigned to me' },
    { key: 'space_type', label: labelOf('space_types', filters.space_type) },
    { key: 'source', label: `Source: ${labelOf('ticket_sources', filters.source)}` },
    { key: 'raised_by', label: `Raised by: ${filters.raised_by}` },
    { key: 'date_from', label: `From ${filters.date_from}` },
    { key: 'date_to', label: `To ${filters.date_to}` },
  ].filter((c) => filters[c.key as keyof typeof filters]);

  const isFiltered = Object.entries(filters).some(([key, value]) => value && !(lockedProjectId && key === 'project_id'));

  const clearFilters = () => {
    changeFilters({ ...NO_FILTERS, project_id: lockedProjectId });
    setSortBy('serial_no');
    setSortDir('desc');
  };

  const toggleSort = (field: string) => {
    if (sortBy === field) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(field);
      setSortDir(field === 'serial_no' || field === 'created_at' || field === 'severity' ? 'desc' : 'asc');
    }
    setPage(1);
  };

  const renderSortHeader = (label: string, field: string, minWidth?: string) => {
    const active = sortBy === field;
    return (
      <th aria-sort={active ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'} style={{ whiteSpace: 'nowrap', minWidth }}>
        <button
          type="button"
          onClick={() => toggleSort(field)}
          title={`Sort by ${label} (${active && sortDir === 'asc' ? 'descending' : 'ascending'})`}
          style={{ background: 'none', border: 'none', padding: 0, font: 'inherit', color: 'inherit', letterSpacing: 'inherit', textTransform: 'inherit', cursor: 'pointer' }}
        >
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '5px',
              color: active ? 'var(--primary)' : 'inherit',
            }}
          >
            <span>{label}</span>
            {active ? (
              sortDir === 'asc' ? (
                <ArrowUp size={13} color="var(--primary)" />
              ) : (
                <ArrowDown size={13} color="var(--primary)" />
              )
            ) : (
              <ArrowUpDown size={12} style={{ opacity: 0.45 }} />
            )}
          </span>
        </button>
      </th>
    );
  };

  const bulkNeedsRemarks = Boolean(statuses.find((s) => s.id === bulkStatusId)?.requires_remarks);
  const handleBulkApply = () => {
    if (selectedIds.length === 0) return;
    return bulk.submit(async () => {
      await apiFetch('/tickets/bulk-update', {
        method: 'POST',
        body: JSON.stringify({
          ticket_ids: selectedIds,
          action_owner_id: bulkOwnerId || undefined,
          status_id: bulkStatusId || undefined,
          deadline_date: bulkDeadline || undefined,
          remarks: (bulkNeedsRemarks && bulkRemarks.trim()) || undefined,
        }),
      });
      setSelectedIds([]);
      setBulkOwnerId('');
      setBulkStatusId('');
      setBulkDeadline('');
      setBulkRemarks('');
      await refreshTicketData(queryClient);
    });
  };

  const handleSaveMeetingNote = (e: React.FormEvent) => {
    e.preventDefault();
    if (!meetingProjectId || !mnTitle.trim()) return;
    return meeting.submit(async () => {
      await apiFetch(`/projects/${meetingProjectId}/meeting-notes`, {
        method: 'POST',
        body: JSON.stringify({
          title: mnTitle,
          attendees: mnAttendees.split(',').map((s) => s.trim()).filter(Boolean),
          summary: mnSummary,
          ticket_ids: selectedIds,
        }),
      });
      setMnTitle('');
      setMnAttendees('');
      setMnSummary('');
      setSelectedIds([]);
      await refreshTicketData(queryClient);
    });
  };

  const handleDeleteMeetingNote = async (id: string, title: string) => {
    if (!(await confirm({ title: 'Delete meeting note', text: `"${title}" will be deleted for everyone.`, confirmLabel: 'Delete' }))) return;
    return meeting.submit(async () => {
      await apiFetch(`/projects/${meetingProjectId}/meeting-notes/${id}`, { method: 'DELETE' });
      await refreshTicketData(queryClient);
    });
  };

  return (
    <div ref={headerRef} className={lockedProjectId ? undefined : 'page-canvas'}>
      {/* Header */}
      <div className="fb-anim" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '18px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          {!lockedProjectId && <h1 style={{ fontSize: '23px', fontWeight: 700 }}>
            {isClient ? PAGE_NAMES.feedback : PAGE_NAMES.tickets}
          </h1>}
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
            {isClient
              ? 'Feedback and tickets shared with you in your projects, with their current status.'
              : 'Find tickets and open one to see its details and progress.'}
          </p>
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', position: 'relative' }}>
          {hasPermission('survey:view') && (
            <button type="button" onClick={() => setShowCharts((s) => !s)} className="btn-primary">
              <BarChart3 size={14} />
              <span>{showCharts ? 'Hide Charts' : 'Charts'}</span>
            </button>
          )}

          {canUseNotes && (
            <button type="button" onClick={() => { meeting.setError(''); setMnProjectId(projectId); setShowMeetingModal(true); }} className="btn-secondary">
              <Calendar size={14} />
              <span>Meeting Notes</span>
            </button>
          )}

          {project && hasPermission('project:configure') && (
            <button type="button" onClick={() => setShowTimers(true)} className="btn-secondary">
              <Clock size={14} />
              <span>Time Limits (SLA)</span>
            </button>
          )}

          {!isClient && (
            <button type="button" aria-pressed={showBoard} onClick={() => { setShowBoard(!showBoard); setShowColumnsMenu(false); setSelectedIds([]); setPage(1); setPageSize(showBoard ? 10 : 50); }} className="btn-secondary">
              <Kanban size={14} />
              <span>{showBoard ? 'Table' : 'Board'}</span>
            </button>
          )}

          {!showBoard && <button
            type="button"
            onClick={() => setShowColumnsMenu((s) => !s)}
            className="btn-secondary"
          >
            <Columns3 size={14} />
            <span>Columns ({visibleCols.length}/{columns.length})</span>
          </button>}

          {showColumnsMenu && (
            <div
              className="ops-card"
              style={{
                position: 'absolute',
                top: '42px',
                right: 0,
                zIndex: 60,
                width: '230px',
                padding: '12px',
                display: 'flex',
                flexDirection: 'column',
                gap: '6px',
              }}
            >
              {columns.map((col) => (
                <label key={col.key} style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12px', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={visibleCols.includes(col.key)}
                    onChange={() => toggleCol(col.key)}
                  />
                  <span>{col.label}</span>
                </label>
              ))}
            </div>
          )}

          {hasPermission('export:excel') && (
            <DownloadButton path={`/tickets/export.xlsx?${queryString}`} fileName="opsdesk-tickets.xlsx" label="Export Excel" />
          )}
        </div>
      </div>

      {!isClient && <SlaAlerts projectId={projectId} onSelectTicket={onSelectTicket} />}
      {showTimers && project && <SlaTimersModal project={project} onClose={() => setShowTimers(false)} />}

      {/* Live Survey Charts Panel */}
      {showCharts && !chartsRes && <QueryCard query={chartsQuery} />}
      {showCharts && chartsRes && (
        <div className="ops-card fb-anim" style={{ marginBottom: '18px', display: 'grid', gridTemplateColumns: '1.2fr 1fr 1fr', gap: '18px' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, marginBottom: '10px' }}>
              By {names.module} ({chartsRes.total} entries)
            </div>
            <div style={{ width: '100%', height: '200px' }}>
              <ResponsiveContainer>
                <BarChart data={chartsRes.by_module}>
                  <XAxis dataKey="name" tick={{ fontSize: 10, fill: 'var(--text-subtle)' }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: 'var(--text-subtle)' }} />
                  <Tooltip {...TOOLTIP_COLORS} />
                  <Bar dataKey="count" fill="var(--primary)" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, marginBottom: '10px' }}>By {names.severity}</div>
            <div style={{ width: '100%', height: '200px' }}>
              <ResponsiveContainer>
                <PieChart>
                  <Pie data={severities.map((row) => ({ ...row, name: labelOf('severities', row.name) }))} dataKey="count" nameKey="name" outerRadius={60} label={({ name, value }) => `${name}: ${value}`}>
                    {severities.map((row, idx) => (
                      <Cell key={row.name} fill={SEVERITY_COLORS[row.name] ?? CHART_COLORS[idx % CHART_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip {...TOOLTIP_COLORS} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, marginBottom: '10px' }}>By Status</div>
            <div style={{ width: '100%', height: '200px' }}>
              <ResponsiveContainer>
                <BarChart data={chartsRes.by_status} layout="vertical">
                  <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: 'var(--text-subtle)' }} />
                  <YAxis dataKey="name" type="category" width={110} tick={{ fontSize: 10, fill: 'var(--text-subtle)' }} />
                  <Tooltip {...TOOLTIP_COLORS} />
                  <Bar dataKey="count" fill="var(--resolved-dot)" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <div className="ops-card fb-anim" style={{ marginBottom: '16px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
        <div style={{ display: 'grid', gridTemplateColumns: `minmax(0, 1.6fr) ${lockedProjectId ? '' : 'minmax(0, 1fr) '}minmax(0, 1fr) auto`, gap: '10px' }}>
          <div style={{ position: 'relative' }}>
            <Search size={14} color="var(--text-subtle)" style={{ position: 'absolute', left: '10px', top: '10px' }} />
            <input
              id={TICKET_SEARCH_ID}
              type="search"
              aria-label="Search tickets"
              title="Shortcut: / or Ctrl+K"
              autoFocus={Boolean(linkState?.focusSearch)}
              value={filters.search}
              onChange={(e) => changeFilters({ search: e.target.value })}
              placeholder={isClient ? 'Search feedback' : 'Search text, ticket # or person'}
              style={{ width: '100%', height: '34px', paddingLeft: '32px', paddingRight: '10px', fontSize: '12.5px' }}
            />
          </div>

          {!lockedProjectId && <select aria-label="Project" value={projectId} onChange={(e) => changeFilters({ project_id: e.target.value, module_id: '', status_id: '' })} style={{ height: '34px', padding: '0 8px', fontSize: '12.5px' }}>
            <option value="">All projects</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>{p.name} ({p.code}){p.space_type ? ` · ${labelOf('space_types', p.space_type)}` : ''}</option>
            ))}
          </select>}

          <select aria-label="Status" value={filters.status_id} onChange={(e) => changeFilters({ status_id: e.target.value })} style={{ height: '34px', padding: '0 8px', fontSize: '12.5px' }}>
            <option value="">All statuses</option>
            {statuses.map((s) => (
              <option key={s.id} value={s.id}>{isClient ? s.client_label : statusLabel(s, statuses)}</option>
            ))}
          </select>

          <button type="button" className="btn-secondary" aria-expanded={showFilters} onClick={() => setShowFilters((v) => !v)} style={{ height: '34px' }}>
            <Filter size={13} /> Filters{chips.length > 0 && ` (${chips.length})`}
          </button>
        </div>

        {showFilters && (
        <div role="group" aria-label="More filters" style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap', fontSize: '12px', padding: '12px', borderRadius: '8px', backgroundColor: 'var(--bg-card-subtle)' }}>
          <select aria-label={names.module} value={filters.module_id} onChange={(e) => changeFilters({ module_id: e.target.value })} disabled={!projectId} style={{ height: '34px', padding: '0 8px', fontSize: '12.5px' }}>
            <option value="">{projectId ? `All ${names.module.toLowerCase()}s` : 'Choose a project first'}</option>
            {modules.map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>
          <select aria-label={names.severity} value={filters.severity} onChange={(e) => changeFilters({ severity: e.target.value })} style={{ height: '34px', padding: '0 8px', fontSize: '12.5px' }}>
            <option value="">All {names.severities}</option>
            {choices('severities').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
          <select aria-label="Open or closed" value={filters.is_closed} onChange={(e) => changeFilters({ is_closed: e.target.value })} style={{ height: '32px', padding: '0 8px' }}>
            <option value="">Open and closed</option>
            <option value="false">Only open</option>
            <option value="true">Only closed</option>
          </select>
          {!isClient && (
            <>
              {!lockedProjectId && <select aria-label="Project visibility" value={filters.space_type} onChange={(e) => changeFilters({ space_type: e.target.value })} style={{ height: '32px', padding: '0 8px' }}>
                <option value="">Client-facing and internal</option>
                {choices('space_types').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
              </select>}
              <select aria-label="Source" value={filters.source} onChange={(e) => changeFilters({ source: e.target.value })} style={{ height: '32px', padding: '0 8px' }}>
                <option value="">All sources</option>
                {choices('ticket_sources').map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
              </select>
              <input
                type="text"
                aria-label="Raised by"
                value={filters.raised_by}
                onChange={(e) => changeFilters({ raised_by: e.target.value })}
                placeholder="Raised by..."
                style={{ height: '32px', padding: '0 10px', width: '140px' }}
              />
            </>
          )}
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
            <span style={{ color: 'var(--text-subtle)' }}>From</span>
            <input type="date" aria-label="From" value={filters.date_from} onChange={(e) => changeFilters({ date_from: e.target.value })} style={{ height: '32px', padding: '0 8px' }} />
            <span style={{ color: 'var(--text-subtle)' }}>To</span>
            <input type="date" aria-label="To" value={filters.date_to} onChange={(e) => changeFilters({ date_to: e.target.value })} style={{ height: '32px', padding: '0 8px' }} />
          </div>
        </div>
        )}

        {chips.length > 0 && (
          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
            {chips.map((c) => (
              <button key={c.key} type="button" className="btn-secondary" title="Remove this filter" aria-label={`Remove filter ${c.label}`} onClick={() => changeFilters({ [c.key]: '' })} style={{ padding: '2px 9px', fontSize: '11.5px', borderRadius: '999px' }}>
                {c.label} <X size={11} />
              </button>
            ))}
          </div>
        )}

        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap', fontSize: '12px' }}>

          <label style={{ display: 'flex', alignItems: 'center', gap: '5px', cursor: 'pointer' }}>
            <input type="checkbox" checked={Boolean(filters.only_mine)} onChange={(e) => changeFilters({ only_mine: e.target.checked ? 'true' : '' })} />
            <span>Only mine</span>
          </label>
          {!isClient && (
            <label style={{ display: 'flex', alignItems: 'center', gap: '5px', cursor: 'pointer' }} title="Open tickets assigned to you">
              <input
                type="checkbox"
                checked={filters.assigned_to_me === 'true' && filters.is_closed === 'false'}
                onChange={(e) => changeFilters(e.target.checked ? { assigned_to_me: 'true', is_closed: 'false' } : { assigned_to_me: '', is_closed: '' })}
              />
              <span>My active queue</span>
            </label>
          )}
          {!isClient && STAFF_CHECKS.map(({ key, label }) => (
            <label key={key} style={{ display: 'flex', alignItems: 'center', gap: '5px', cursor: 'pointer' }}>
              <input type="checkbox" checked={Boolean(filters[key])} onChange={(e) => changeFilters({ [key]: e.target.checked ? 'true' : '' })} />
              <span>{label}</span>
            </label>
          ))}

          <button type="button" onClick={clearFilters} className="btn-secondary" style={{ padding: '4px 10px', fontSize: '12px' }}>
            <Filter size={12} /> Clear filters
          </button>

          <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--text-subtle)' }}>
            <select aria-label="Rows per page" value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); }} style={{ height: '30px', padding: '0 6px' }}>
              {[5, 10, 25, 50].map((n) => <option key={n} value={n}>{n} rows</option>)}
            </select>
            <Pager page={page} pages={totalPages} total={total} onPage={setPage} />
          </div>
        </div>
      </div>

      {showBoard && <TicketBoard tickets={tickets} statuses={statuses} canMove={canBulkStatus} onSelectTicket={onSelectTicket} />}

      {/* Table */}
      <div className="ops-card fb-anim" style={{ display: showBoard ? 'none' : undefined, padding: 0, overflowX: 'auto' }}>
        <table className="ops-table">
          <thead>
            <tr>
              {canSelect && (
                <th style={{ width: '36px' }}>
                  <input
                    type="checkbox"
                    aria-label="Select all"
                    checked={tickets.length > 0 && tickets.every((t) => selectedIds.includes(t.id))}
                    onChange={() =>
                      setSelectedIds((prev) =>
                        tickets.every((t) => prev.includes(t.id)) ? [] : tickets.map((t) => t.id)
                      )
                    }
                  />
                </th>
              )}
              {visibleCols.includes('serial') && renderSortHeader('ID', 'serial_no')}
              {visibleCols.includes('project') && renderSortHeader('Project', 'project')}
              {visibleCols.includes('module') && renderSortHeader(names.module, 'module')}
              {visibleCols.includes('category') && renderSortHeader('Category', 'category')}
              {visibleCols.includes('date') && renderSortHeader('Date', 'created_at')}
              {visibleCols.includes('severity') && renderSortHeader(names.severity, 'severity')}
              {visibleCols.includes('raised_by') && renderSortHeader('Raised By', 'raised_by')}
              {visibleCols.includes('description') && renderSortHeader('Description', 'subject', '280px')}
              {visibleCols.includes('status') && renderSortHeader('Status', 'status')}
              {visibleCols.includes('deadline') && renderSortHeader('Deadline', 'deadline_date')}
              {visibleCols.includes('owner') && <th>Action Owner & Emails</th>}
            </tr>
          </thead>
          <tbody>
            {tickets.length === 0 ? (
              <TableNote colSpan={visibleCols.length + (canSelect ? 1 : 0)} query={ticketsQuery} isEmpty empty={isFiltered ? (
                <>
                  No matching tickets found.{' '}
                  <button type="button" onClick={clearFilters} className="btn-secondary" style={{ marginLeft: '8px', padding: '4px 10px', fontSize: '12px' }}>Show all</button>
                </>
              ) : 'No tickets yet.'} />
            ) : (
              tickets.map((t) => (
                <tr key={t.id} {...rowProps(() => onSelectTicket(t.id))}>
                  {canSelect && (
                    <td onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        aria-label={`Select ${t.ticket_number}`}
                        checked={selectedIds.includes(t.id)}
                        onChange={() =>
                          setSelectedIds((prev) => (prev.includes(t.id) ? prev.filter((x) => x !== t.id) : [...prev, t.id]))
                        }
                      />
                    </td>
                  )}
                  {visibleCols.includes('serial') && (
                    <td>
                      {!isClient && <div className="font-mono" style={{ fontWeight: 700, color: 'var(--primary)' }}>{t.serial_no}</div>}
                      <div className="font-mono" style={{ fontSize: '11px', color: 'var(--text-subtle)' }}>{t.ticket_number}</div>
                    </td>
                  )}
                  {visibleCols.includes('project') && (
                    <td>
                      <div style={{ fontWeight: 600 }}>{t.project.name}</div>
                      {!isClient && <div style={{ fontSize: '11px', color: 'var(--text-subtle)', textTransform: 'uppercase' }}>{labelOf('space_types', t.project.space_type ?? '')}</div>}
                    </td>
                  )}
                  {visibleCols.includes('module') && <td>{t.module?.name || names.noModule}</td>}
                  {visibleCols.includes('category') && <td>{t.category?.name || '—'}</td>}
                  {visibleCols.includes('date') && (
                    <td style={{ fontSize: '12px', color: 'var(--text-subtle)', whiteSpace: 'nowrap' }}>
                      {new Date(t.created_at).toLocaleDateString()}
                    </td>
                  )}
                  {visibleCols.includes('severity') && (
                    <td><span className={`badge badge-${t.severity}`}><span className="badge-dot" />{labelOf('severities', t.severity)}</span></td>
                  )}
                  {visibleCols.includes('raised_by') && <td>{t.raised_by_name}</td>}
                  {visibleCols.includes('description') && (
                    <td>
                      <div style={{ fontWeight: 600, marginBottom: '2px' }}>{t.subject}</div>
                      <div style={{ fontSize: '12px', color: 'var(--text-muted)', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
                        {t.original_description}
                      </div>
                      {t.attachments.length > 0 && (
                        <div style={{ fontSize: '11px', color: 'var(--primary)', marginTop: '4px' }}>
                          {t.attachments.length} attachment(s)
                        </div>
                      )}
                    </td>
                  )}
                  {visibleCols.includes('status') && (
                    <td>
                      <StatusBadge status={t.status} />
                      {t.is_blocked && !isClient && <div style={{ fontSize: '10.5px', color: 'var(--urgent-text)', marginTop: '3px', fontWeight: 600 }}>BLOCKED</div>}
                      {t.reopened_by_client && <div style={{ fontSize: '10.5px', color: 'var(--high-text)', marginTop: '3px', fontWeight: 600 }}>Reopened by client</div>}
                      <div style={{ marginTop: '3px' }}><SlaBadge sla={t.sla} isClosed={t.status.is_closed} /></div>
                    </td>
                  )}
                  {visibleCols.includes('deadline') && (
                    <td style={{ fontSize: '12px', whiteSpace: 'nowrap' }}>{dayLabel(t.deadline_date)}</td>
                  )}
                  {visibleCols.includes('owner') && (
                    <td>
                      <div style={{ fontWeight: 600 }}>{t.action_owner?.name || 'Unassigned'}</div>
                      {t.routing_preview && (
                        <div style={{ fontSize: '10.5px', color: 'var(--text-subtle)', marginTop: '2px' }}>
                          <div>To: {t.routing_preview.to_emails.join(', ')}</div>
                          {t.routing_preview.cc_emails.length > 0 && (
                            <div>CC: {t.routing_preview.cc_emails.slice(0, 2).join(', ')}{t.routing_preview.cc_emails.length > 2 ? '…' : ''}</div>
                          )}
                        </div>
                      )}
                    </td>
                  )}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Sticky Bulk Action Bar (GSAP Slide Reveal) */}
      {selectedIds.length > 0 && canSelect && (
        <div
          ref={bulkBarRef}
          className="ops-card bulk-bar"
          style={{
            position: 'fixed',
            bottom: '20px',
            // Centred with margins: the slide-in animation overwrites any CSS transform
            width: 'fit-content',
            margin: '0 auto',
            flexWrap: 'wrap',
            zIndex: 80,
            display: 'flex',
            alignItems: 'center',
            gap: '10px',
            boxShadow: 'var(--shadow-lg)',
            borderColor: 'var(--primary)',
          }}
        >
          <span style={{ fontSize: '12.5px', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '6px' }}>
            <CheckSquare size={15} color="var(--primary)" /> {selectedIds.length} selected
          </span>
          <FormError message={bulk.error} />
          {canBulkEdit && (
            <>
          <select aria-label="Assign owner" value={bulkOwnerId} onChange={(e) => setBulkOwnerId(e.target.value)} style={{ width: '210px', height: '32px', padding: '0 8px', fontSize: '12px' }}>
            <option value="">Assign owner...</option>
            {staffUsers.map((u) => <option key={u.id} value={u.id}>{personLabel(u, u.role.name)}</option>)}
          </select>
          {canBulkStatus && <><select aria-label="Set status" value={bulkStatusId} onChange={(e) => setBulkStatusId(e.target.value)} style={{ width: '180px', height: '32px', padding: '0 8px', fontSize: '12px' }}>
            <option value="">Set status...</option>
            {statuses.map((s) => <option key={s.id} value={s.id}>{statusLabel(s, statuses)}{s.requires_deadline ? ' (deadline required)' : ''}{s.requires_remarks ? ' (remarks required)' : ''}</option>)}
          </select>
          <input type="date" aria-label="Deadline" value={bulkDeadline} onChange={(e) => setBulkDeadline(e.target.value)} style={{ height: '32px', padding: '0 8px', fontSize: '12px' }} /></>}
          {bulkNeedsRemarks && <input type="text" aria-label="Remarks" value={bulkRemarks} onChange={(e) => setBulkRemarks(e.target.value)} placeholder="Remarks for all selected tickets" style={{ width: '220px', height: '32px', padding: '0 8px', fontSize: '12px' }} />}
          <button type="button" onClick={handleBulkApply} disabled={bulk.submitting || !(bulkOwnerId || bulkStatusId || bulkDeadline)} className="btn-primary">{bulk.submitting ? 'Applying...' : 'Apply to Selected'}</button>
            </>
          )}
          <button type="button" onClick={() => { setSelectedIds([]); bulk.setError(''); }} className="btn-secondary">Clear</button>
        </div>
      )}

      {/* Meeting Notes Modal */}
      {showMeetingModal && (
        <Modal title="Meeting Notes" onClose={() => setShowMeetingModal(false)} maxWidth="640px">
          <div style={{ marginBottom: '12px' }}>
            <Field label="Project *">
              <select required disabled={Boolean(lockedProjectId)} value={mnProjectId} onChange={(e) => setMnProjectId(e.target.value)}>
                <option value="" disabled>Select project...</option>
                {projects.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.code})</option>)}
              </select>
            </Field>
          </div>

          {canWriteNotes && mnProjectId && (
            <form onSubmit={handleSaveMeetingNote} style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginBottom: '18px' }}>
              <Field label="Title *"><input required minLength={3} maxLength={200} value={mnTitle} onChange={(e) => setMnTitle(e.target.value)} /></Field>
              <Field label="Attendees" hint="Separate with commas"><input value={mnAttendees} onChange={(e) => setMnAttendees(e.target.value)} /></Field>
              <Field label="Summary and decisions *"><textarea rows={3} required value={mnSummary} onChange={(e) => setMnSummary(e.target.value)} /></Field>
              <p style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>
                {selectedIds.length > 0 ? `Will be linked to the ${selectedIds.length} selected ticket(s).` : 'Select tickets in the list first to link them.'}
              </p>
              <FormError message={meeting.error} />
              <button type="submit" disabled={meeting.submitting} className="btn-primary" style={{ alignSelf: 'flex-end' }}>{meeting.submitting ? 'Saving...' : 'Save Meeting Note'}</button>
            </form>
          )}

          {mnProjectId && !meetingsQuery.data && <QueryCard query={meetingsQuery} />}
          {meetingsQuery.data?.data.length === 0 && <p style={{ fontSize: '12.5px', color: 'var(--text-subtle)' }}>No meeting notes for this project yet.</p>}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {(meetingsQuery.data?.data || []).map((m) => (
              <div key={m.id} className="ops-card" style={{ padding: '12px', backgroundColor: 'var(--bg-card-subtle)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', fontWeight: 600, fontSize: '13.5px' }}>
                  {m.title}
                  {canWriteNotes && (
                    <button type="button" disabled={meeting.submitting} onClick={() => handleDeleteMeetingNote(m.id, m.title)} aria-label={`Delete ${m.title}`} title="Delete" className="btn-secondary" style={{ padding: '2px 7px' }}>
                      <Trash2 size={12} />
                    </button>
                  )}
                </div>
                <div style={{ fontSize: '11.5px', color: 'var(--text-subtle)', marginBottom: '4px' }}>
                  {[new Date(m.meeting_date).toLocaleString(), ...m.attendees].join(' · ')}
                </div>
                <div style={{ fontSize: '12.5px' }}>{m.summary}</div>
              </div>
            ))}
          </div>
        </Modal>
      )}
    </div>
  );
};
