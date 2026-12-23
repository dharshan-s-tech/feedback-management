import React, { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  BarChart3,
  Filter,
  Search,
  Columns3,
  Calendar,
  X,
  CheckSquare,
  ArrowUp,
  ArrowDown,
  ArrowUpDown,
} from 'lucide-react';
import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiFetch, ProjectItem, TicketRow, WorkflowStatusItem } from '../lib/api';
import { useSearchParams } from 'react-router-dom';
import { DownloadButton, FormError, TableNote } from '../components/Feedback';
import { useSubmit } from '../lib/useSubmit';
import { useAuth } from '../context/AuthContext';
import { useSlideReveal, useStaggerEntrance } from '../lib/motion';

interface FeedbackWorkspacePageProps {
  onSelectTicket: (id: string) => void;
  defaultOnlyMine?: boolean;
}

const ALL_COLUMNS = [
  { key: 'serial', label: 'ID / Sl No' },
  { key: 'project', label: 'Project' },
  { key: 'module', label: 'Module' },
  { key: 'category', label: 'Category' },
  { key: 'date', label: 'Date' },
  { key: 'severity', label: 'Severity' },
  { key: 'raised_by', label: 'Raised By' },
  { key: 'description', label: 'Description' },
  { key: 'status', label: 'Status' },
  { key: 'deadline', label: 'Deadline' },
  { key: 'owner', label: 'Action Owner & To/CC' },
];

const CHART_COLORS = ['#8B5A2B', '#B88655', '#587D44', '#C04A2F', '#A37B56', '#6E451F'];

export const FeedbackWorkspacePage: React.FC<FeedbackWorkspacePageProps> = ({
  onSelectTicket,
  defaultOnlyMine = false,
}) => {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const isClient = user?.role.dashboard_archetype === 'client';

  const [searchParams] = useSearchParams();
  const [projectId, setProjectId] = useState(searchParams.get('project_id') || '');
  const [spaceType, setSpaceType] = useState('');
  const [moduleId, setModuleId] = useState('');
  const [severity, setSeverity] = useState('');
  const [statusId, setStatusId] = useState('');
  const [source, setSource] = useState('');
  const [raisedBy, setRaisedBy] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [search, setSearch] = useState('');
  const [onlyMine, setOnlyMine] = useState(defaultOnlyMine);
  const [sortBy, setSortBy] = useState<string>('serial_no');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  const [showCharts, setShowCharts] = useState(false);
  const [showColumnsMenu, setShowColumnsMenu] = useState(false);
  const [showMeetingModal, setShowMeetingModal] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkOwnerId, setBulkOwnerId] = useState('');
  const [bulkStatusId, setBulkStatusId] = useState('');
  const [bulkDeadline, setBulkDeadline] = useState('');

  const bulk = useSubmit();
  const meeting = useSubmit();

  // Meeting note form
  const [mnTitle, setMnTitle] = useState('');
  const [mnAttendees, setMnAttendees] = useState('');
  const [mnSummary, setMnSummary] = useState('');

  const defaultCols = useMemo(
    () =>
      isClient
        ? ['serial', 'project', 'module', 'category', 'date', 'severity', 'description', 'status']
        : ALL_COLUMNS.map((c) => c.key),
    [isClient]
  );
  const [visibleCols, setVisibleCols] = useState<string[]>(
    user?.preferences?.column_filters?.feedback || defaultCols
  );

  const bulkBarRef = useSlideReveal(selectedIds.length > 0);
  const headerRef = useStaggerEntrance('.fb-anim', []);

  const { data: projectsRes } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });
  const projects = projectsRes?.data || [];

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
    queryKey: ['rbac-users'],
    queryFn: () => apiFetch<{ data: Array<{ id: string; name: string; role: { name: string } }> }>('/rbac/users'),
    enabled: !isClient,
  });
  const staffUsers = (usersRes?.data || []).filter((u) => u.role.name !== 'Client');

  const queryString = useMemo(() => {
    const p = new URLSearchParams();
    if (projectId) p.set('project_id', projectId);
    if (spaceType) p.set('space_type', spaceType);
    if (moduleId) p.set('module_id', moduleId);
    if (severity) p.set('severity', severity);
    if (statusId) p.set('status_id', statusId);
    if (source) p.set('source', source);
    if (raisedBy) p.set('raised_by', raisedBy);
    if (dateFrom) p.set('date_from', dateFrom);
    if (dateTo) p.set('date_to', dateTo);
    if (search) p.set('search', search);
    if (onlyMine) p.set('only_mine', 'true');
    p.set('sort_by', sortBy);
    p.set('sort_dir', sortDir);
    p.set('page', String(page));
    p.set('page_size', String(pageSize));
    return p.toString();
  }, [projectId, spaceType, moduleId, severity, statusId, source, raisedBy, dateFrom, dateTo, search, onlyMine, sortBy, sortDir, page, pageSize]);

  const ticketsQuery = useQuery({
    queryKey: ['tickets', queryString],
    queryFn: () => apiFetch<{ data: TicketRow[]; total: number }>(`/tickets?${queryString}`),
  });
  const ticketsRes = ticketsQuery.data;
  const tickets = ticketsRes?.data || [];
  const total = ticketsRes?.total || 0;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  const { data: chartsRes } = useQuery({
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

  const meetingProjectId = projectId || projects[0]?.id;
  const { data: meetingsRes, refetch: refetchMeetings, error: meetingsError } = useQuery({
    queryKey: ['meeting-notes', meetingProjectId],
    queryFn: () =>
      apiFetch<{ data: Array<{ id: string; title: string; meeting_date: string; summary: string; attendees: string[] }> }>(
        `/projects/${meetingProjectId}/meeting-notes`
      ),
    enabled: showMeetingModal && Boolean(meetingProjectId),
  });

  const toggleCol = async (key: string) => {
    const next = visibleCols.includes(key) ? visibleCols.filter((c) => c !== key) : [...visibleCols, key];
    setVisibleCols(next);
    await apiFetch('/auth/preferences', {
      method: 'PATCH',
      body: JSON.stringify({ column_filters: { feedback: next } }),
    }).catch(() => {});
  };

  const clearFilters = () => {
    setProjectId('');
    setSpaceType('');
    setModuleId('');
    setSeverity('');
    setStatusId('');
    setSource('');
    setRaisedBy('');
    setDateFrom('');
    setDateTo('');
    setSearch('');
    setSortBy('serial_no');
    setSortDir('desc');
    setPage(1);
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
      <th
        onClick={() => toggleSort(field)}
        title={`Sort by ${label} (${active && sortDir === 'asc' ? 'descending' : 'ascending'})`}
        style={{
          cursor: 'pointer',
          userSelect: 'none',
          whiteSpace: 'nowrap',
          minWidth,
        }}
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
      </th>
    );
  };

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
        }),
      });
      setSelectedIds([]);
      setBulkOwnerId('');
      setBulkStatusId('');
      setBulkDeadline('');
      await queryClient.invalidateQueries({ queryKey: ['tickets'] });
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
      await refetchMeetings();
    });
  };

  return (
    <div ref={headerRef} className="page-canvas">
      {/* Header */}
      <div className="fb-anim" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '18px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '23px', fontWeight: 700 }}>
            {isClient ? 'Feedback List (SPOC)' : 'Feedback List & Manage Triage'}
          </h1>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
            {isClient
              ? 'Track observations across your assigned external projects. Survey charts use active filters.'
              : 'Filter observations, update action owners/statuses/deadlines, link meeting notes, and export Excel.'}
          </p>
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', position: 'relative' }}>
          <button type="button" onClick={() => setShowCharts((s) => !s)} className="btn-primary">
            <BarChart3 size={14} />
            <span>{showCharts ? 'Hide Survey Charts' : 'Survey Charts'}</span>
          </button>

          {!isClient && (
            <button type="button" onClick={() => { meeting.setError(''); setShowMeetingModal(true); }} className="btn-secondary">
              <Calendar size={14} />
              <span>Meeting Notes</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => setShowColumnsMenu((s) => !s)}
            className="btn-secondary"
          >
            <Columns3 size={14} />
            <span>Column filter ({visibleCols.length}/{ALL_COLUMNS.length})</span>
          </button>

          {showColumnsMenu && (
            <div
              className="ops-card"
              style={{
                position: 'absolute',
                top: '42px',
                right: '130px',
                zIndex: 60,
                width: '230px',
                padding: '12px',
                display: 'flex',
                flexDirection: 'column',
                gap: '6px',
              }}
            >
              {ALL_COLUMNS.filter((c) => !(isClient && (c.key === 'owner' || c.key === 'raised_by'))).map((col) => (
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

          <DownloadButton path={`/tickets/export.xlsx?${queryString}`} fileName="opsdesk-tickets.xlsx" label="Export Excel" />
        </div>
      </div>

      {/* Live Survey Charts Panel */}
      {showCharts && chartsRes && (
        <div className="ops-card fb-anim" style={{ marginBottom: '18px', display: 'grid', gridTemplateColumns: '1.2fr 1fr 1fr', gap: '18px' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, marginBottom: '10px' }}>
              By Project Module ({chartsRes.total} entries)
            </div>
            <div style={{ width: '100%', height: '200px' }}>
              <ResponsiveContainer>
                <BarChart data={chartsRes.by_module}>
                  <XAxis dataKey="name" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#8B5A2B" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, marginBottom: '10px' }}>By Severity</div>
            <div style={{ width: '100%', height: '200px' }}>
              <ResponsiveContainer>
                <PieChart>
                  <Pie data={chartsRes.by_severity} dataKey="count" nameKey="name" outerRadius={72} label>
                    {chartsRes.by_severity.map((_, idx) => (
                      <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, marginBottom: '10px' }}>By Status</div>
            <div style={{ width: '100%', height: '200px' }}>
              <ResponsiveContainer>
                <BarChart data={chartsRes.by_status} layout="vertical">
                  <XAxis type="number" tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <YAxis dataKey="name" type="category" width={110} tick={{ fontSize: 10, fill: '#94a3b8' }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#587D44" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <div className="ops-card fb-anim" style={{ marginBottom: '16px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
        <div style={{ display: 'grid', gridTemplateColumns: '1.6fr 1fr 1fr 1fr 1fr', gap: '10px' }}>
          <div style={{ position: 'relative' }}>
            <Search size={14} color="#94a3b8" style={{ position: 'absolute', left: '10px', top: '10px' }} />
            <input
              type="text"
              value={search}
              onChange={(e) => { setSearch(e.target.value); setPage(1); }}
              placeholder="Search observations, ticket #, raised by..."
              style={{ width: '100%', height: '34px', paddingLeft: '32px', paddingRight: '10px', fontSize: '12.5px' }}
            />
          </div>

          <select value={projectId} onChange={(e) => { setProjectId(e.target.value); setModuleId(''); setPage(1); }} style={{ height: '34px', padding: '0 8px', fontSize: '12.5px' }}>
            <option value="">All accessible projects</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>[{p.space_type.toUpperCase()}] {p.name}</option>
            ))}
          </select>

          <select value={moduleId} onChange={(e) => { setModuleId(e.target.value); setPage(1); }} disabled={!projectId} style={{ height: '34px', padding: '0 8px', fontSize: '12.5px' }}>
            <option value="">{projectId ? 'All project modules' : 'Pick project for modules'}</option>
            {modules.map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>

          <select value={severity} onChange={(e) => { setSeverity(e.target.value); setPage(1); }} style={{ height: '34px', padding: '0 8px', fontSize: '12.5px' }}>
            <option value="">All severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>

          <select value={statusId} onChange={(e) => { setStatusId(e.target.value); setPage(1); }} style={{ height: '34px', padding: '0 8px', fontSize: '12.5px' }}>
            <option value="">All statuses</option>
            {statuses.map((s) => (
              <option key={s.id} value={s.id}>{isClient ? s.client_label : s.name}</option>
            ))}
          </select>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap', fontSize: '12px' }}>
          {!isClient && (
            <>
              <select value={spaceType} onChange={(e) => setSpaceType(e.target.value)} style={{ height: '32px', padding: '0 8px' }}>
                <option value="">All spaces</option>
                <option value="internal">Internal</option>
                <option value="external">External</option>
              </select>
              <select value={source} onChange={(e) => setSource(e.target.value)} style={{ height: '32px', padding: '0 8px' }}>
                <option value="">All sources</option>
                <option value="client_portal">Client Portal</option>
                <option value="business_support_portal">Business Support</option>
                <option value="developer_portal">Developer Portal</option>
                <option value="email">Inbound Email</option>
              </select>
              <input
                type="text"
                value={raisedBy}
                onChange={(e) => setRaisedBy(e.target.value)}
                placeholder="Raised by..."
                style={{ height: '32px', padding: '0 10px', width: '140px' }}
              />
            </>
          )}
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <span style={{ color: 'var(--text-subtle)' }}>From</span>
            <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} style={{ height: '32px', padding: '0 8px' }} />
            <span style={{ color: 'var(--text-subtle)' }}>To</span>
            <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} style={{ height: '32px', padding: '0 8px' }} />
          </div>

          <label style={{ display: 'flex', alignItems: 'center', gap: '5px', cursor: 'pointer' }}>
            <input type="checkbox" checked={onlyMine} onChange={(e) => setOnlyMine(e.target.checked)} />
            <span>Only mine</span>
          </label>

          <button type="button" onClick={clearFilters} className="btn-secondary" style={{ padding: '4px 10px', fontSize: '12px' }}>
            <Filter size={12} /> Clear filters
          </button>

          <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--text-subtle)' }}>
            <span>Showing {tickets.length} of {total}</span>
            <select value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); }} style={{ height: '30px', padding: '0 6px' }}>
              {[5, 10, 25, 50].map((n) => <option key={n} value={n}>{n} rows</option>)}
            </select>
            <button type="button" className="btn-secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} style={{ padding: '4px 8px' }}>Prev</button>
            <span>{page}/{totalPages}</span>
            <button type="button" className="btn-secondary" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)} style={{ padding: '4px 8px' }}>Next</button>
          </div>
        </div>
      </div>

      {/* Table */}
      <div className="ops-card fb-anim" style={{ padding: 0, overflowX: 'auto' }}>
        <table className="ops-table">
          <thead>
            <tr>
              {!isClient && (
                <th style={{ width: '36px' }}>
                  <input
                    type="checkbox"
                    checked={tickets.length > 0 && tickets.every((t) => selectedIds.includes(t.id))}
                    onChange={() =>
                      setSelectedIds((prev) =>
                        tickets.every((t) => prev.includes(t.id)) ? [] : tickets.map((t) => t.id)
                      )
                    }
                  />
                </th>
              )}
              {visibleCols.includes('serial') && renderSortHeader('ID / Sl No', 'serial_no')}
              {visibleCols.includes('project') && renderSortHeader('Project', 'project')}
              {visibleCols.includes('module') && renderSortHeader('Module', 'module')}
              {visibleCols.includes('category') && renderSortHeader('Category', 'category')}
              {visibleCols.includes('date') && renderSortHeader('Date', 'created_at')}
              {visibleCols.includes('severity') && renderSortHeader('Severity', 'severity')}
              {visibleCols.includes('raised_by') && !isClient && renderSortHeader('Raised By', 'raised_by')}
              {visibleCols.includes('description') && renderSortHeader('Observation / Description', 'subject', '280px')}
              {visibleCols.includes('status') && renderSortHeader('Status', 'status')}
              {visibleCols.includes('deadline') && renderSortHeader('Deadline', 'deadline_date')}
              {visibleCols.includes('owner') && !isClient && <th>Action Owner & Routing</th>}
            </tr>
          </thead>
          <tbody>
            {tickets.length === 0 ? (
              <TableNote colSpan={12} query={ticketsQuery} isEmpty empty="No matching tickets found." />
            ) : (
              tickets.map((t) => (
                <tr key={t.id} className="clickable" onClick={() => onSelectTicket(t.id)}>
                  {!isClient && (
                    <td onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={selectedIds.includes(t.id)}
                        onChange={() =>
                          setSelectedIds((prev) => (prev.includes(t.id) ? prev.filter((x) => x !== t.id) : [...prev, t.id]))
                        }
                      />
                    </td>
                  )}
                  {visibleCols.includes('serial') && (
                    <td>
                      <div className="font-mono" style={{ fontWeight: 700, color: 'var(--primary)' }}>{t.serial_no}</div>
                      <div className="font-mono" style={{ fontSize: '11px', color: 'var(--text-subtle)' }}>{t.ticket_number}</div>
                    </td>
                  )}
                  {visibleCols.includes('project') && (
                    <td>
                      <div style={{ fontWeight: 600 }}>{t.project.name}</div>
                      <div style={{ fontSize: '11px', color: 'var(--text-subtle)', textTransform: 'uppercase' }}>{t.project.space_type}</div>
                    </td>
                  )}
                  {visibleCols.includes('module') && <td>{t.module?.name || '—'}</td>}
                  {visibleCols.includes('category') && <td>{t.category?.name || '—'}</td>}
                  {visibleCols.includes('date') && (
                    <td style={{ fontSize: '12px', color: 'var(--text-subtle)', whiteSpace: 'nowrap' }}>
                      {new Date(t.created_at).toLocaleDateString()}
                    </td>
                  )}
                  {visibleCols.includes('severity') && (
                    <td><span className={`badge badge-${t.severity}`}><span className="badge-dot" />{t.severity}</span></td>
                  )}
                  {visibleCols.includes('raised_by') && !isClient && <td>{t.raised_by_name}</td>}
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
                      <span className={`badge ${t.status.is_closed ? 'badge-resolved' : 'badge-progress'}`}>
                        {t.status.name}
                      </span>
                      {t.is_blocked && !isClient && <div style={{ fontSize: '10.5px', color: '#ef4444', marginTop: '3px', fontWeight: 600 }}>BLOCKED</div>}
                    </td>
                  )}
                  {visibleCols.includes('deadline') && (
                    <td style={{ fontSize: '12px', whiteSpace: 'nowrap' }}>{t.deadline_date || '—'}</td>
                  )}
                  {visibleCols.includes('owner') && !isClient && (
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
      {selectedIds.length > 0 && !isClient && (
        <div
          ref={bulkBarRef}
          className="ops-card"
          style={{
            position: 'fixed',
            bottom: '20px',
            // Centred with margins: the slide-in animation overwrites any CSS transform
            left: '20px',
            right: '20px',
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
          <select value={bulkOwnerId} onChange={(e) => setBulkOwnerId(e.target.value)} style={{ height: '32px', padding: '0 8px', fontSize: '12px' }}>
            <option value="">Assign owner...</option>
            {staffUsers.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
          </select>
          <select value={bulkStatusId} onChange={(e) => setBulkStatusId(e.target.value)} style={{ height: '32px', padding: '0 8px', fontSize: '12px' }}>
            <option value="">Set status...</option>
            {statuses.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <input type="date" value={bulkDeadline} onChange={(e) => setBulkDeadline(e.target.value)} style={{ height: '32px', padding: '0 8px', fontSize: '12px' }} />
          <button type="button" onClick={handleBulkApply} disabled={bulk.submitting} className="btn-primary">{bulk.submitting ? 'Applying...' : 'Apply Bulk'}</button>
          <button type="button" onClick={() => { setSelectedIds([]); bulk.setError(''); }} className="btn-secondary">Clear</button>
        </div>
      )}

      {/* Meeting Notes Modal */}
      {showMeetingModal && (
        <div className="modal-overlay" onClick={() => setShowMeetingModal(false)}>
          <div className="modal-content" onClick={(e) => e.stopPropagation()} style={{ maxWidth: '640px', padding: '22px', overflowY: 'auto' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
              <h2 style={{ fontSize: '17px', fontWeight: 700 }}>Project Meeting Notes</h2>
              <button aria-label="Close" type="button" onClick={() => setShowMeetingModal(false)} style={{ background: 'none', border: 'none', cursor: 'pointer' }}><X size={18} /></button>
            </div>

            {!projectId && (
              <p style={{ fontSize: '12.5px', color: 'var(--text-subtle)', marginBottom: '10px' }}>
                Using project: <strong>{projects[0]?.name || 'None'}</strong> (select a project in filter bar to target a specific project).
              </p>
            )}

            <form onSubmit={handleSaveMeetingNote} style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginBottom: '18px' }}>
              <input type="text" required value={mnTitle} onChange={(e) => setMnTitle(e.target.value)} placeholder="Meeting title (e.g. CAG Weekly Sync)" style={{ height: '34px', padding: '0 10px' }} />
              <input type="text" value={mnAttendees} onChange={(e) => setMnAttendees(e.target.value)} placeholder="Attendees (comma-separated)" style={{ height: '34px', padding: '0 10px' }} />
              <textarea rows={3} required value={mnSummary} onChange={(e) => setMnSummary(e.target.value)} placeholder="Summary & decisions (links automatically to any checked rows in table)" style={{ padding: '8px 10px' }} />
              <FormError message={meeting.error || meetingsError?.message} />
              <button type="submit" disabled={meeting.submitting} className="btn-primary" style={{ alignSelf: 'flex-end' }}>{meeting.submitting ? 'Saving...' : 'Save Meeting Note'}</button>
            </form>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {(meetingsRes?.data || []).map((m) => (
                <div key={m.id} className="ops-card" style={{ padding: '12px', backgroundColor: 'var(--bg-card-subtle)' }}>
                  <div style={{ fontWeight: 600, fontSize: '13.5px' }}>{m.title}</div>
                  <div style={{ fontSize: '11.5px', color: 'var(--text-subtle)', marginBottom: '4px' }}>
                    {new Date(m.meeting_date).toLocaleString()} · {m.attendees.join(', ')}
                  </div>
                  <div style={{ fontSize: '12.5px' }}>{m.summary}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
