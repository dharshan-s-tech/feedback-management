import React, { useState } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { Layers, Plus } from 'lucide-react';
import { apiFetch, ProjectItem, TicketRow } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { CountLink, EmptyState, FlagBadge, QueryCard, SpaceBadge, StatusBadge, TableNote } from '../components/Feedback';
import { ClientUpdates } from '../components/ClientUpdates';
import { BreachedCount, SlaAlerts, SlaBadge } from '../components/SlaControls';
import { fieldNames, PAGE_NAMES, ticketsLink } from '../lib/access';
import { useStaggerEntrance } from '../lib/motion';
import { rowProps } from '../lib/rowProps';
import { dayLabel } from '../lib/text';
import { Tabs } from '../components/Tabs';
import { TicketPreview } from '../components/TicketPreview';
import { projectStatusBadge, useOptions } from '../lib/options';

const RECENT_FILTERS = [
  { key: '', label: 'All' },
  { key: 'false', label: 'Open' },
  { key: 'true', label: 'Closed' },
];

export const DeveloperWorkspacePage: React.FC<{ onSelectTicket: (id: string) => void }> = ({
  onSelectTicket,
}) => {
  const { user } = useAuth();
  const { labelOf } = useOptions();
  const navigate = useNavigate();

  const projectsQuery = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });
  const projects = projectsQuery.data?.data || [];

  const [onlyActive, setOnlyActive] = useState(false);
  const myTicketsQuery = useQuery({
    queryKey: ['tickets', 'assigned-to-me', onlyActive],
    queryFn: () => apiFetch<{ data: TicketRow[]; total: number }>(`/tickets?assigned_to_me=true&page_size=15${onlyActive ? '&is_closed=false' : ''}`),
  });
  const myTickets = myTicketsQuery.data?.data || [];

  const ref = useStaggerEntrance('.dev-anim', [projects.length, myTickets.length]);

  return (
    <div ref={ref} className="page-canvas">
      <div className="dev-anim" style={{ marginBottom: '20px' }}>
        <h1 style={{ fontSize: '23px', fontWeight: 700 }}>{PAGE_NAMES.dev}</h1>
        <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
          Your projects and the tickets assigned to you.{user?.teams.length ? ` Your teams: ${user.teams.map((t) => t.name).join(', ')}.` : ''}
        </p>
      </div>

      <SlaAlerts onSelectTicket={onSelectTicket} />

      <h2 className="dev-anim" style={{ fontSize: '14px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-subtle)', marginBottom: '10px' }}>
        My Assigned Projects{projectsQuery.data && ` (${projects.length})`}
      </h2>
      {!projectsQuery.data ? (
        <QueryCard query={projectsQuery} />
      ) : projects.length === 0 ? (
        <EmptyState icon={Layers} title="No projects yet" text="You are not in any project. Ask your administrator or team lead to add you to one." />
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: '14px', marginBottom: '24px' }}>
          {projects.map((p) => (
            <div key={p.id} className="ops-card ops-card-lift dev-anim" style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <FlagBadge flag={p.project_flag} />
                  <span className="font-mono" style={{ fontSize: '11.5px', fontWeight: 700, color: 'var(--primary)' }}>{p.code}</span>
                </div>
                <SpaceBadge space={p.space_type} />
              </div>
              <div style={{ fontSize: '16px', fontWeight: 700 }}>{p.name}</div>
              <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>{p.description || 'No description yet'}</div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', fontSize: '12px', paddingTop: '8px', borderTop: '1px solid var(--border-subtle)' }}>
                <span style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  <CountLink to={ticketsLink(p.id, { is_closed: 'false' })} label="Open" count={p.stats.open} />
                  <CountLink to={ticketsLink(p.id, { is_closed: 'false', only_blocked: 'true' })} label="Blocked" count={p.stats.blocked} alert />
                  <BreachedCount count={p.stats.sla_breached} />
                </span>
                <button type="button" className="btn-secondary" style={{ padding: '3px 9px', fontSize: '11.5px' }} onClick={() => navigate(`/projects/${p.slug}`)}>
                  Open →
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <h2 className="dev-anim" style={{ fontSize: '14px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-subtle)', marginBottom: '10px' }}>
        Tickets Assigned to Me{myTicketsQuery.data && ` (${myTicketsQuery.data.total})`}
      </h2>
      <label className="dev-anim" style={{ display: 'flex', alignItems: 'center', gap: '5px', fontSize: '12px', cursor: 'pointer', marginBottom: '10px' }}>
        <input type="checkbox" checked={onlyActive} onChange={(e) => setOnlyActive(e.target.checked)} /> My active queue (hide closed tickets)
      </label>
      <div className="ops-card dev-anim" style={{ padding: 0, overflowX: 'auto' }}>
        <table className="ops-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Project</th>
              <th>Module</th>
              <th>Priority</th>
              <th>Subject</th>
              <th>Status</th>
              <th>Deadline</th>
            </tr>
          </thead>
          <tbody>
            {myTickets.length === 0 ? (
              <TableNote colSpan={7} query={myTicketsQuery} isEmpty empty="No tickets currently assigned directly to you." />
            ) : (
              myTickets.map((t) => (
                <tr key={t.id} {...rowProps(() => onSelectTicket(t.id))}>
                  <td className="font-mono" style={{ fontWeight: 700, color: 'var(--primary)', whiteSpace: 'nowrap' }}>#{t.ticket_number}</td>
                  <td>{t.project.name}</td>
                  <td>{t.module?.name || '—'}</td>
                  <td><span className={`badge badge-${t.severity}`}>{labelOf('severities', t.severity)}</span></td>
                  <td>
                    <TicketPreview ticket={t}><span style={{ fontWeight: 600 }}>{t.subject}</span></TicketPreview>
                    {t.bs_translated_brief && (
                      <div style={{ fontSize: '11.5px', color: 'var(--primary)', marginTop: '2px' }}>
                        Team summary: {t.bs_translated_brief}
                      </div>
                    )}
                  </td>
                  <td>
                    <StatusBadge status={t.status} />
                    {t.is_blocked && <span className="badge badge-critical" style={{ marginLeft: '6px' }}>BLOCKED</span>}
                    {t.reopened_by_client && <span className="badge badge-high" style={{ marginLeft: '6px' }}>Reopened by client</span>}
                    <div style={{ marginTop: '3px' }}><SlaBadge sla={t.sla} isClosed={t.status.is_closed} /></div>
                  </td>
                  <td>{dayLabel(t.deadline_date)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export const ClientPortalPage: React.FC<{
  onRaiseForProject: (projectId: string) => void;
  onSelectTicket: (id: string) => void;
}> = ({ onRaiseForProject, onSelectTicket }) => {
  const { user } = useAuth();
  const { labelOf } = useOptions();
  const projectsQuery = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });
  const projects = projectsQuery.data?.data || [];

  const names = fieldNames(true);
  const [isClosed, setIsClosed] = useState('');
  const ticketsQuery = useQuery({
    queryKey: ['tickets', 'client-home', isClosed],
    queryFn: () => apiFetch<{ data: TicketRow[] }>(`/tickets?page_size=15${isClosed && `&is_closed=${isClosed}`}`),
    placeholderData: keepPreviousData,
  });
  const tickets = ticketsQuery.data?.data || [];

  const ref = useStaggerEntrance('.cli-anim', [projects.length, tickets.length]);

  return (
    <div ref={ref} className="page-canvas">
      <div className="cli-anim" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '23px', fontWeight: 700 }}>{PAGE_NAMES.client}</h1>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
            Welcome back, {user?.name}. Add a ticket for one of your projects and follow what happens with it.
          </p>
        </div>
      </div>

      <ClientUpdates onSelectTicket={onSelectTicket} />

      {!projectsQuery.data ? (
        <QueryCard query={projectsQuery} />
      ) : projects.length === 0 ? (
        <EmptyState icon={Layers} title="No projects yet" text="No projects are assigned to your account yet. Please contact support. As soon as you are added to a project, you can add tickets and follow them here." />
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))', gap: '16px', marginBottom: '24px' }}>
          {projects.map((p) => (
            <div key={p.id} className="ops-card ops-card-lift cli-anim" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Layers size={16} color="var(--primary)" />
                  <h2 style={{ fontSize: '17px', fontWeight: 700 }}><Link to={`/projects/${p.slug}`} style={{ color: 'inherit' }}>{p.name}</Link></h2>
                </div>
                <span className={projectStatusBadge(p.status)}>{labelOf('project_statuses', p.status)}</span>
              </div>

              <div style={{ padding: '10px 12px', borderRadius: '8px', backgroundColor: 'var(--bg-card-subtle)', fontSize: '12.5px' }}>
                <div style={{ fontSize: '10.5px', fontWeight: 700, color: 'var(--text-subtle)', marginBottom: '3px' }}>
                  LATEST UPDATE
                </div>
                {p.health_summary || 'No status update yet.'}
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '12.5px' }}>
                <span style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  <CountLink to={ticketsLink(p.id, { is_closed: 'false' })} label="Open" count={p.stats.open} />
                  <CountLink to={ticketsLink(p.id, { is_closed: 'true' })} label="Closed" count={p.stats.closed} />
                </span>
                <button type="button" className="btn-primary" onClick={() => onRaiseForProject(p.id)}>
                  <Plus size={14} /> New Ticket
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="cli-anim" style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap', marginBottom: '10px' }}>
        <h2 style={{ fontSize: '14px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-subtle)' }}>Recent Tickets</h2>
        <Tabs items={RECENT_FILTERS} value={isClosed} onChange={setIsClosed} />
        <Link to="/feedback" style={{ marginLeft: 'auto', fontSize: '12.5px', color: 'var(--primary)' }}>View all tickets →</Link>
      </div>
      <div className="ops-card cli-anim" style={{ padding: 0, overflowX: 'auto' }}>
        <table className="ops-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Project</th>
              <th>{names.module}</th>
              <th>Category</th>
              <th>{names.severity}</th>
              <th>{names.subject}</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            <TableNote colSpan={7} query={ticketsQuery} isEmpty={tickets.length === 0} empty={isClosed ? 'No tickets here.' : 'You have no tickets yet. Use New Ticket to report your first issue.'} />
            {tickets.map((t) => (
              <tr key={t.id} {...rowProps(() => onSelectTicket(t.id))}>
                <td className="font-mono" style={{ fontWeight: 700, color: 'var(--primary)', whiteSpace: 'nowrap' }}>#{t.ticket_number}</td>
                <td>{t.project.name}</td>
                <td>{t.module?.name || names.noModule}</td>
                <td>{t.category?.name || '—'}</td>
                <td><span className={`badge badge-${t.severity}`}>{labelOf('severities', t.severity)}</span></td>
                <td>
                  <TicketPreview ticket={t}><span style={{ fontWeight: 600 }}>{t.subject}</span></TicketPreview>
                  {t.client_status_note && (
                    <div style={{ fontSize: '11.5px', color: 'var(--resolved-text)', marginTop: '2px' }}>Update: {t.client_status_note}</div>
                  )}
                </td>
                <td><StatusBadge status={t.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
