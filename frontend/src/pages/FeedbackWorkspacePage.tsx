import React, { useState } from 'react';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowDown, ArrowUp, BarChart3, Calendar, CheckSquare, ChevronDown, Clock, Columns3, Filter, Kanban, MoreHorizontal, Paperclip, RotateCcw, Search, ShieldAlert, Table2, Trash2, X } from 'lucide-react';
import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiFetch, ProjectItem, TicketRow, WorkflowStatusItem } from '../lib/api';
import { useLocation, useSearchParams } from 'react-router-dom';
import { DownloadButton, FormError, QueryCard, StatusBadge, TableNote } from '../components/Feedback';
import { MenuItem, Popover } from '../components/Popover';
import { Tabs } from '../components/Tabs';
import { CopyNumber, DeadlineBadge, QuickEdit } from '../components/TicketCells';
import { AdvancedOptions, Field, Modal } from '../components/Modal';
import { TicketBoard } from '../components/TicketBoard';
import { SlaAlerts, SlaBadge, SlaTimersModal } from '../components/SlaControls';
import { Pager } from '../components/ListControls';
import { fieldNames, PAGE_NAMES, TICKET_SEARCH_ID } from '../lib/access';
import { statusLabel } from '../lib/text';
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

type SortDir = 'asc' | 'desc';
interface Column {
  key: string;
  label: string;
  /** What the server sorts by, and the names of both directions. The first one is used first. */
  sort: string;
  order: ReadonlyArray<readonly [SortDir, string]>;
}

const A_TO_Z = [['asc', 'Sort A to Z'], ['desc', 'Sort Z to A']] as const;
const NEWEST = [['desc', 'Newest first'], ['asc', 'Oldest first']] as const;

// The order here is the order in the table
const ALL_COLUMNS: Column[] = [
  { key: 'serial', label: 'ID', sort: 'serial_no', order: NEWEST },
  { key: 'project', label: 'Project', sort: 'project', order: A_TO_Z },
  { key: 'module', label: 'Module', sort: 'module', order: A_TO_Z },
  { key: 'status', label: 'Status', sort: 'status', order: [['asc', 'Open first'], ['desc', 'Finished first']] },
  { key: 'severity', label: 'Priority', sort: 'severity', order: [['desc', 'Highest first'], ['asc', 'Lowest first']] },
  { key: 'owner', label: 'Assigned To', sort: 'owner', order: A_TO_Z },
  { key: 'category', label: 'Category', sort: 'category', order: A_TO_Z },
  { key: 'description', label: 'Summary', sort: 'subject', order: A_TO_Z },
  { key: 'date', label: 'Date', sort: 'created_at', order: NEWEST },
  { key: 'deadline', label: 'Deadline', sort: 'deadline_date', order: [['asc', 'Soonest first'], ['desc', 'Latest first']] },
  { key: 'raised_by', label: 'Raised By', sort: 'raised_by', order: A_TO_Z },
];
const STAFF_COLUMNS = ['owner', 'raised_by'];
// The others wait under Columns, so that the table fits on a laptop screen
const EXTRA_COLUMNS = ['category', 'date', 'raised_by'];
// Names under which the choices are kept in the preferences of the user
const COLUMNS_PREFERENCE = 'tickets';
const DENSITY_PREFERENCE = 'tickets_density';

const CHART_COLORS = ['primary', 'high-dot', 'resolved-dot', 'urgent-dot', 'low-dot', 'text-subtle'].map((name) => `var(--${name})`);

const SEVERITY_COLORS: Record<string, string> = { critical: 'var(--urgent-dot)', high: 'var(--high-dot)', medium: 'var(--medium-dot)', low: 'var(--low-dot)' };

const TOOLTIP_COLORS = {
  contentStyle: { backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-subtle)' },
  itemStyle: { color: 'var(--text-main)' },
};

const NO_FILTERS = {
  project_id: '',
  space_type: '',
  module_id: '',
  category_id: '',
  severity: '',
  status_id: '',
  source: '',
  raised_by: '',
  date_from: '',
  date_to: '',
  search: '',
  only_mine: '',
  assigned_to_me: '',
  action_owner_id: '',
  unassigned: '',
  is_closed: '',
  only_blocked: '',
  needs_review: '',
  sla_breached: '',
};

const STAFF_CHECKS = [
  { key: 'only_blocked', label: 'Blocked' },
  { key: 'needs_review', label: 'Under review' },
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
  const [sortDir, setSortDir] = useState<SortDir>('desc');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [view, setView] = useState<'table' | 'board' | 'charts'>('table');
  const showBoard = view === 'board';
  const showCharts = view === 'charts';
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
    c.key === 'module' ? { ...c, label: names.module } : c
  );
  const preferences = user?.preferences?.column_filters;
  const [chosenCols, setChosenCols] = useState<string[]>(preferences?.[COLUMNS_PREFERENCE] || columns.map((c) => c.key).filter((key) => !EXTRA_COLUMNS.includes(key)));
  const [compact, setCompact] = useState(Boolean(preferences?.[DENSITY_PREFERENCE]?.includes('compact')));
  const visible = columns.filter((c) => chosenCols.includes(c.key));
  const [rowError, setRowError] = useState('');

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

  const { data: categoriesRes } = useQuery({
    queryKey: ['categories', projectId],
    queryFn: () => apiFetch<{ data: Array<{ id: string; name: string }> }>(`/projects/${projectId}/categories`),
    enabled: Boolean(projectId),
  });
  const categories = categoriesRes?.data || [];

  const { data: usersRes } = useQuery({
    queryKey: ['rbac-users', 'active'],
    queryFn: () => apiFetch<{ data: UserRow[] }>('/rbac/users'),
    enabled: canBulkEdit,
  });
  // The same rule as on the server: everybody, or else yourself and the people who report to you
  const canAssignAnyone = hasPermission('ticket:triage') || hasPermission('ticket:assign');
  const colleagues = (usersRes?.data || []).filter((u) => u.role.dashboard_archetype !== 'client');
  const staffUsers = colleagues.filter(
    (u) =>
      canAssignAnyone || u.id === user?.id || (hasPermission('ticket:assign_juniors') && u.reports_to_id === user?.id)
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

  const savePreference = (key: string, value: string[]) =>
    apiFetch('/auth/preferences', { method: 'PATCH', body: JSON.stringify({ column_filters: { [key]: value } }) })
      .then(refreshUser) // or the old choice comes back with the next visit of this page
      .catch(() => {});

  const toggleCol = (key: string) => {
    const next = chosenCols.includes(key) ? chosenCols.filter((c) => c !== key) : [...chosenCols, key];
    setChosenCols(next);
    void savePreference(COLUMNS_PREFERENCE, next);
  };

  const nameOf = (list: Array<{ id: string; name: string }>, id: string, other: string) => list.find((item) => item.id === id)?.name ?? other;
  const chosenStatus = statuses.find((s) => s.id === filters.status_id);

  // Every active filter except the search text and the project, which are always in view
  const chips = [
    { key: 'space_type', label: labelOf('space_types', filters.space_type) },
    { key: 'status_id', label: `Status: ${(chosenStatus && (isClient ? chosenStatus.client_label : statusLabel(chosenStatus, statuses))) ?? '...'}` },
    { key: 'is_closed', label: filters.is_closed === 'true' ? 'Only closed' : 'Only open' },
    ...STAFF_CHECKS,
    { key: 'sla_breached', label: 'Past the time limit' },
    { key: 'only_mine', label: 'Only mine' },
    { key: 'assigned_to_me', label: 'Assigned to me' },
    { key: 'action_owner_id', label: `Assigned to: ${nameOf(colleagues, filters.action_owner_id, '...')}` },
    { key: 'unassigned', label: 'Unassigned' },
    { key: 'severity', label: `${names.severity}: ${labelOf('severities', filters.severity)}` },
    { key: 'module_id', label: `${names.module}: ${nameOf(modules, filters.module_id, '...')}` },
    { key: 'category_id', label: `Category: ${nameOf(categories, filters.category_id, '...')}` },
    { key: 'source', label: `Source: ${labelOf('ticket_sources', filters.source)}` },
    { key: 'raised_by', label: `Raised by: ${filters.raised_by}` },
    { key: 'date_from', label: `From ${filters.date_from}` },
    { key: 'date_to', label: `To ${filters.date_to}` },
  ].filter((c): c is { key: keyof typeof filters; label: string } => Boolean(filters[c.key as keyof typeof filters]));

  const isFiltered = Object.entries(filters).some(([key, value]) => value && !(lockedProjectId && key === 'project_id'));

  const clearFilters = () => {
    changeFilters({ ...NO_FILTERS, project_id: lockedProjectId });
    setSortBy('serial_no');
    setSortDir('desc');
  };

  const views = [
    { key: 'table' as const, label: 'List', icon: Table2 },
    ...(isClient ? [] : [{ key: 'board' as const, label: 'Board', icon: Kanban }]),
    ...(hasPermission('survey:view') ? [{ key: 'charts' as const, label: 'Charts', icon: BarChart3 }] : []),
  ];

  // Parts of the menus behind the column names
  const pick = (key: keyof typeof filters, all: string, options: Array<{ value: string; label: string }>, close: () => void, more: Partial<typeof filters> = {}) => (
    <div className="menu-options">
      {[{ value: '', label: all }, ...options].map((o) => (
        <MenuItem key={o.value} active={filters[key] === o.value} onClick={() => { changeFilters({ ...more, [key]: o.value }); close(); }}>{o.label}</MenuItem>
      ))}
    </div>
  );
  const check = (key: keyof typeof filters, label: string) => (
    <label key={key} className="menu-check">
      <input type="checkbox" checked={filters[key] === 'true'} onChange={(e) => changeFilters({ [key]: e.target.checked ? 'true' : '' })} /> {label}
    </label>
  );
  const asOptions = (list: Array<{ id: string; name: string }>) => list.map((item) => ({ value: item.id, label: item.name }));
  // A chosen project decides which statuses, modules and categories exist
  const NEW_PROJECT = { module_id: '', category_id: '', status_id: '' };
  const nameOfStatus = (s: WorkflowStatusItem) => (isClient ? s.client_label : statusLabel(s, statuses));
  const inProject = (content: React.ReactNode) => (projectId ? content : <p className="menu-note">Choose a project first, then you can filter here.</p>);

  const columnFilters: Record<string, (close: () => void) => React.ReactNode> = {
    serial: () => check('only_mine', 'Only mine'),
    project: (close) => (
      <>
        {!lockedProjectId && pick('project_id', 'All projects', projects.map((p) => ({ value: p.id, label: `${p.name} (${p.code})` })), close, NEW_PROJECT)}
        {!isClient && !lockedProjectId && pick('space_type', 'External and internal', choices('space_types'), close)}
      </>
    ),
    status: (close) => (
      <>
        {pick('status_id', 'All statuses', statuses.map((s) => ({ value: s.id, label: nameOfStatus(s) })), close)}
        {pick('is_closed', 'Open and closed', [{ value: 'false', label: 'Only open' }, { value: 'true', label: 'Only closed' }], close)}
        {!isClient && STAFF_CHECKS.map((c) => check(c.key, c.label))}
      </>
    ),
    owner: (close) => (
      <>
        <MenuItem active={filters.assigned_to_me === 'true' && filters.is_closed === 'false'} onClick={() => { changeFilters({ assigned_to_me: 'true', is_closed: 'false', action_owner_id: '', unassigned: '' }); close(); }}>My active queue</MenuItem>
        <MenuItem active={Boolean(filters.unassigned)} onClick={() => { changeFilters({ assigned_to_me: '', action_owner_id: '', unassigned: 'true' }); close(); }}>Unassigned</MenuItem>
        {pick('action_owner_id', 'Everybody', colleagues.map((u) => ({ value: u.id, label: personLabel(u, u.role.name) })), close, { assigned_to_me: '', unassigned: '' })}
      </>
    ),
    severity: (close) => pick('severity', `All ${names.severities}`, choices('severities'), close),
    module: (close) => inProject(pick('module_id', `All ${names.module.toLowerCase()}s`, asOptions(modules), close)),
    category: (close) => inProject(pick('category_id', 'All categories', asOptions(categories), close)),
    raised_by: (close) => (
      <>
        <input type="text" aria-label="Raised by" placeholder="Name" value={filters.raised_by} onChange={(e) => changeFilters({ raised_by: e.target.value })} />
        {pick('source', 'All sources', choices('ticket_sources'), close)}
      </>
    ),
    date: () => (
      <>
        <label className="menu-date">From <input type="date" value={filters.date_from} onChange={(e) => changeFilters({ date_from: e.target.value })} /></label>
        <label className="menu-date">To <input type="date" value={filters.date_to} onChange={(e) => changeFilters({ date_to: e.target.value })} /></label>
      </>
    ),
    deadline: () => !isClient && check('sla_breached', 'Past the time limit'),
  };

  // The same filters in one place, also for hidden columns and for the board
  const select = (key: keyof typeof filters, label: string, all: string, options: Array<{ value: string; label: string }>) => (
    <Field label={label}>
      <select value={filters[key]} onChange={(e) => changeFilters({ [key]: e.target.value })}>
        <option value="">{all}</option>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </Field>
  );
  const filterPanel = (
    <div className="filter-panel">
      {select('status_id', 'Status', 'All statuses', statuses.map((s) => ({ value: s.id, label: nameOfStatus(s) })))}
      {select('severity', names.severity, `All ${names.severities}`, choices('severities'))}
      <div>
        {check('only_mine', 'Only mine')}
        {!isClient && (
          <>
            <label className="menu-check" title="Open tickets assigned to you">
              <input
                type="checkbox"
                checked={filters.assigned_to_me === 'true' && filters.is_closed === 'false'}
                onChange={(e) => changeFilters(e.target.checked ? { assigned_to_me: 'true', is_closed: 'false', action_owner_id: '', unassigned: '' } : { assigned_to_me: '', is_closed: '' })}
              /> My active queue
            </label>
            {STAFF_CHECKS.map((c) => check(c.key, c.label))}
            {check('sla_breached', 'Past the time limit')}
          </>
        )}
      </div>
      <AdvancedOptions title="More filters">
        {select('is_closed', 'Open or closed', 'Open and closed', [{ value: 'false', label: 'Only open' }, { value: 'true', label: 'Only closed' }])}
        {projectId && select('module_id', names.module, `All ${names.module.toLowerCase()}s`, asOptions(modules))}
        {projectId && select('category_id', 'Category', 'All categories', asOptions(categories))}
        {!isClient && (
          <>
            {!lockedProjectId && select('space_type', 'Project visibility', 'External and internal', choices('space_types'))}
            {select('source', 'Source', 'All sources', choices('ticket_sources'))}
            <Field label="Raised by"><input type="text" value={filters.raised_by} onChange={(e) => changeFilters({ raised_by: e.target.value })} /></Field>
          </>
        )}
        <Field label="From"><input type="date" value={filters.date_from} onChange={(e) => changeFilters({ date_from: e.target.value })} /></Field>
        <Field label="To"><input type="date" value={filters.date_to} onChange={(e) => changeFilters({ date_to: e.target.value })} /></Field>
      </AdvancedOptions>
    </div>
  );

  const columnMenu = (column: Column) => {
    const active = sortBy === column.sort;
    const Arrow = sortDir === 'asc' ? ArrowUp : ArrowDown;
    return (
      <Popover
        key={column.key}
        label={`Sort or filter by ${column.label}`}
        className={`column-button${active ? ' active' : ''}`}
        trigger={<>{column.label} {active && <Arrow size={12} />}<ChevronDown size={13} /></>}
      >
        {(close) => {
          const filter = columnFilters[column.key]?.(close);
          return (
            <>
              {column.order.map(([dir, label]) => (
                <MenuItem key={dir} active={active && sortDir === dir} onClick={() => { setSortBy(column.sort); setSortDir(dir); setPage(1); close(); }}>{label}</MenuItem>
              ))}
              {filter && <div className="menu-filter">{filter}</div>}
            </>
          );
        }}
      </Popover>
    );
  };

  const shortened = (text: string) => <div className="one-line cell-short" title={text}>{text}</div>;

  const cell = (t: TicketRow, key: string): React.ReactNode => {
    switch (key) {
      case 'serial':
        return <span className="cell-line font-mono" title={isClient ? undefined : `No. ${t.serial_no}`}><strong style={{ color: 'var(--primary)' }}>{t.ticket_number}</strong><CopyNumber number={t.ticket_number} /></span>;
      case 'status':
        return (
          <span className="cell-line">
            {canBulkStatus ? <QuickEdit ticket={t} field="status" onError={setRowError} /> : <StatusBadge status={t.status} />}
            {t.is_blocked && <span role="img" aria-label="Blocked" title={`Blocked: ${t.blocker_reason ?? ''}`} style={{ display: 'inline-flex', color: 'var(--urgent-text)' }}><ShieldAlert size={14} /></span>}
            {t.reopened_by_client && <span role="img" aria-label="Reopened by client" title="Reopened by client" style={{ display: 'inline-flex', color: 'var(--high-text)' }}><RotateCcw size={14} /></span>}
          </span>
        );
      case 'owner':
        return canBulkEdit ? <QuickEdit ticket={t} field="owner" onError={setRowError} /> : t.action_owner?.name || 'Unassigned';
      case 'severity':
        return <span className={`badge badge-${t.severity}`}><span className="badge-dot" />{labelOf('severities', t.severity)}</span>;
      case 'description':
        return (
          <span className="cell-line" title={t.subject}>
            <span className="one-line" style={{ fontWeight: 600 }}>{t.subject}</span>
            {t.attachments.length > 0 && <span title={`${t.attachments.length} attachment(s)`} style={{ display: 'inline-flex', alignItems: 'center', gap: '2px', fontSize: '11px', color: 'var(--text-subtle)' }}><Paperclip size={11} />{t.attachments.length}</span>}
          </span>
        );
      case 'deadline':
        return <span className="cell-line"><SlaBadge sla={t.sla} isClosed={t.status.is_closed} />{(t.deadline_date || !t.sla?.enabled) && <DeadlineBadge day={t.deadline_date} isClosed={t.status.is_closed} />}</span>;
      case 'project':
        return shortened(t.project.name);
      case 'module':
        return shortened(t.module?.name || names.noModule);
      case 'category':
        return shortened(t.category?.name || '—');
      case 'raised_by':
        return shortened(t.raised_by_name);
      case 'date':
        return new Date(t.created_at).toLocaleDateString();
    }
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
      <div className="fb-anim" style={{ display: 'flex', alignItems: 'center', gap: '10px 14px', flexWrap: 'wrap', marginBottom: '14px' }}>
        {!lockedProjectId && <h1 style={{ fontSize: '23px', fontWeight: 700 }}>{isClient ? PAGE_NAMES.feedback : PAGE_NAMES.tickets}</h1>}
        {views.length > 1 && (
          <Tabs
            value={view}
            items={views}
            onChange={(key) => {
              setView(key);
              if ((key === 'board') !== showBoard) {
                setSelectedIds([]);
                setPage(1);
                setPageSize(key === 'board' ? 50 : 10);
              }
            }}
          />
        )}
        {canUseNotes && (
          <Popover label="Meeting notes and time limits" trigger={<><MoreHorizontal size={14} /> <span>More</span> <ChevronDown size={13} /></>}>
            {(close) => (
              <>
                <MenuItem onClick={() => { close(); meeting.setError(''); setMnProjectId(projectId); setShowMeetingModal(true); }}><span className="cell-line"><Calendar size={14} /> Meeting Notes</span></MenuItem>
                {hasPermission('project:configure') && (
                  <MenuItem disabled={!project} onClick={() => { close(); setShowTimers(true); }}>
                    <span className="cell-line"><Clock size={14} /> Time Limits (SLA){!project && ': choose a project first'}</span>
                  </MenuItem>
                )}
              </>
            )}
          </Popover>
        )}
      </div>

      <div className="fb-anim" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center', marginBottom: '12px' }}>
        <div style={{ position: 'relative', flex: '1 1 220px' }}>
          <Search size={14} color="var(--text-subtle)" style={{ position: 'absolute', left: '10px', top: '10px' }} />
          <input
            id={TICKET_SEARCH_ID}
            type="search"
            aria-label="Search tickets"
            title="Shortcut: / or Ctrl+K"
            autoFocus={Boolean(linkState?.focusSearch)}
            value={filters.search}
            onChange={(e) => changeFilters({ search: e.target.value })}
            placeholder={isClient ? 'Search tickets' : 'Search text, ticket # or person'}
            style={{ width: '100%', height: '34px', paddingLeft: '32px', paddingRight: '10px', fontSize: '12.5px' }}
          />
        </div>
        {!lockedProjectId && (
          <select aria-label="Project" value={projectId} onChange={(e) => changeFilters({ project_id: e.target.value, ...NEW_PROJECT })} style={{ flex: '0 1 210px', minWidth: '130px', height: '34px', padding: '0 8px', fontSize: '12.5px' }}>
            <option value="">All projects</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.code})</option>)}
          </select>
        )}
        <Popover label="Filters" align="right" trigger={<><Filter size={14} /> <span>Filters{chips.length > 0 && ` (${chips.length})`}</span> <ChevronDown size={13} /></>}>
          {() => filterPanel}
        </Popover>
        {!showBoard && (
          <Popover label="Choose columns" align="right" trigger={<><Columns3 size={14} /> <span>Columns</span></>}>
            {() => (
              <>
                {columns.map((col) => (
                  <label key={col.key} className="menu-check">
                    <input type="checkbox" checked={chosenCols.includes(col.key)} onChange={() => toggleCol(col.key)} /> {col.label}
                  </label>
                ))}
                <div className="menu-filter">
                  <label className="menu-check">
                    <input type="checkbox" checked={compact} onChange={(e) => { setCompact(e.target.checked); void savePreference(DENSITY_PREFERENCE, e.target.checked ? ['compact'] : []); }} /> Compact rows
                  </label>
                </div>
              </>
            )}
          </Popover>
        )}
        {hasPermission('export:excel') && <DownloadButton path={`/tickets/export.xlsx?${queryString}`} fileName="opsdesk-tickets.xlsx" label="Export Excel" />}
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

      {chips.length > 0 && (
        <div role="group" aria-label="Active filters" style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', marginBottom: '12px' }}>
          {chips.map((c) => (
            <button key={c.key} type="button" className="btn-secondary" title="Remove this filter" aria-label={`Remove filter ${c.label}`} onClick={() => changeFilters({ [c.key]: '' })} style={{ padding: '3px 10px', fontSize: '11.5px', borderRadius: '999px' }}>
              {c.label} <X size={11} />
            </button>
          ))}
          <button type="button" className="menu-item" onClick={clearFilters} style={{ width: 'auto', fontSize: '11.5px' }}>Clear all</button>
        </div>
      )}
      {rowError && <div style={{ marginBottom: '12px' }}><FormError message={rowError} /></div>}

      {showBoard && <TicketBoard tickets={tickets} statuses={statuses} canMove={canBulkStatus} onSelectTicket={onSelectTicket} />}

      {/* Table */}
      <div className="ops-card fb-anim ticket-table" style={{ display: showBoard ? 'none' : undefined }}>
        <table className={`ops-table${compact ? ' compact' : ''}`}>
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
              {visible.map((c) => (
                <th key={c.key} data-column={c.key} aria-sort={sortBy === c.sort ? (sortDir === 'asc' ? 'ascending' : 'descending') : undefined}>{columnMenu(c)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ticketsQuery.isLoading ? (
              Array.from({ length: 6 }, (_, row) => (
                <tr key={row} aria-hidden={row > 0}>
                  <td colSpan={visible.length + (canSelect ? 1 : 0)}><div className="skeleton" role={row ? undefined : 'status'} aria-label="Loading tickets" /></td>
                </tr>
              ))
            ) : tickets.length === 0 ? (
              <TableNote colSpan={visible.length + (canSelect ? 1 : 0)} query={ticketsQuery} isEmpty empty={isFiltered ? (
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
                  {visible.map((c) => <td key={c.key} data-column={c.key}>{cell(t, c.key)}</td>)}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div style={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: '10px', flexWrap: 'wrap', marginTop: '12px' }}>
        <select aria-label="Rows per page" value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); }} style={{ height: '30px', padding: '0 6px', fontSize: '12px' }}>
          {[5, 10, 25, 50].map((n) => <option key={n} value={n}>{n} rows</option>)}
        </select>
        <Pager page={page} pages={totalPages} total={total} onPage={setPage} />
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
