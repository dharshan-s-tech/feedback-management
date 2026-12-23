import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Layers, Plus, ShieldCheck } from 'lucide-react';
import { apiFetch, ProjectItem, TicketRow } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useStaggerEntrance } from '../lib/motion';

export const DeveloperWorkspacePage: React.FC<{ onSelectTicket: (id: string) => void }> = ({
  onSelectTicket,
}) => {
  const { user } = useAuth();
  const navigate = useNavigate();

  const { data: projectsRes } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });
  const projects = projectsRes?.data || [];

  const { data: myTicketsRes } = useQuery({
    queryKey: ['tickets', 'only_mine=true'],
    queryFn: () => apiFetch<{ data: TicketRow[]; total: number }>('/tickets?only_mine=true&page_size=15'),
  });
  const myTickets = myTicketsRes?.data || [];

  const ref = useStaggerEntrance('.dev-anim', [projects.length, myTickets.length]);

  return (
    <div ref={ref} className="page-canvas">
      <div className="dev-anim" style={{ marginBottom: '20px' }}>
        <h1 style={{ fontSize: '23px', fontWeight: 700 }}>Developer Workspace — {user?.name}</h1>
        <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
          Assigned Internal & External projects across your teams ({user?.teams.map((t) => t.name).join(', ') || 'Direct'}).
        </p>
      </div>

      <h2 className="dev-anim" style={{ fontSize: '14px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-subtle)', marginBottom: '10px' }}>
        My Assigned Projects ({projects.length})
      </h2>
      {projects.length === 0 ? (
        <div className="ops-card dev-anim" style={{ marginBottom: '24px', color: 'var(--text-subtle)', fontSize: '13px' }}>
          No projects assigned to you yet. Ask your Super Admin or Lead to assign you to an Internal or External project.
        </div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: '14px', marginBottom: '24px' }}>
          {projects.map((p) => (
            <div key={p.id} className="ops-card dev-anim" style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span className="font-mono" style={{ fontSize: '11.5px', fontWeight: 700, color: 'var(--primary)' }}>{p.code}</span>
                <span className={`badge ${p.space_type === 'internal' ? 'badge-medium' : 'badge-progress'}`}>
                  {p.space_type.toUpperCase()}
                </span>
              </div>
              <div style={{ fontSize: '16px', fontWeight: 700 }}>{p.name}</div>
              <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>{p.description || 'Active project workspace'}</div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px', paddingTop: '8px', borderTop: '1px solid var(--border-subtle)' }}>
                <span>Open: <strong>{p.stats.open}</strong> · Blocked: <strong style={{ color: p.stats.blocked > 0 ? '#ef4444' : 'inherit' }}>{p.stats.blocked}</strong></span>
                <button type="button" className="btn-secondary" style={{ padding: '3px 9px', fontSize: '11.5px' }} onClick={() => navigate('/feedback')}>
                  Queue →
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <h2 className="dev-anim" style={{ fontSize: '14px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-subtle)', marginBottom: '10px' }}>
        Tickets Assigned to Me ({myTickets.length})
      </h2>
      <div className="ops-card dev-anim" style={{ padding: 0, overflowX: 'auto' }}>
        <table className="ops-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Project</th>
              <th>Module</th>
              <th>Severity</th>
              <th>Subject & BS Translated Brief</th>
              <th>Status</th>
              <th>Deadline</th>
            </tr>
          </thead>
          <tbody>
            {myTickets.length === 0 ? (
              <tr><td colSpan={7} style={{ textAlign: 'center', padding: '24px', color: 'var(--text-subtle)' }}>No tickets currently assigned directly to you.</td></tr>
            ) : (
              myTickets.map((t) => (
                <tr key={t.id} className="clickable" onClick={() => onSelectTicket(t.id)}>
                  <td className="font-mono" style={{ fontWeight: 700, color: 'var(--primary)' }}>#{t.ticket_number}</td>
                  <td>{t.project.name}</td>
                  <td>{t.module?.name || '—'}</td>
                  <td><span className={`badge badge-${t.severity}`}>{t.severity}</span></td>
                  <td>
                    <div style={{ fontWeight: 600 }}>{t.subject}</div>
                    {t.bs_translated_brief && (
                      <div style={{ fontSize: '11.5px', color: 'var(--primary)', marginTop: '2px' }}>
                        BS Brief: {t.bs_translated_brief}
                      </div>
                    )}
                  </td>
                  <td><span className="badge badge-progress">{t.status.name}</span></td>
                  <td>{t.deadline_date || '—'}</td>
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
  const { data: projectsRes } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });
  const projects = projectsRes?.data || [];

  const { data: ticketsRes, isLoading, error } = useQuery({
    queryKey: ['tickets', 'client-home'],
    queryFn: () => apiFetch<{ data: TicketRow[] }>('/tickets?page_size=15'),
  });
  const tickets = ticketsRes?.data || [];

  const ref = useStaggerEntrance('.cli-anim', [projects.length, tickets.length]);

  return (
    <div ref={ref} className="page-canvas">
      <div className="cli-anim" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '23px', fontWeight: 700 }}>Welcome back, {user?.name}</h1>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
            Track status across your assigned external projects and raise observations using project-specific modules.
          </p>
        </div>
        <div className="badge badge-resolved" style={{ padding: '6px 12px' }}>
          <ShieldCheck size={14} /> Strictly Isolated External Workspace
        </div>
      </div>

      {projects.length === 0 ? (
        <div className="ops-card cli-anim" style={{ marginBottom: '24px', color: 'var(--text-subtle)', fontSize: '13px' }}>
          No external projects are assigned to your account yet. Once an Admin or Business Support assigns you to an external project, you can submit feedback and track status here.
        </div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))', gap: '16px', marginBottom: '24px' }}>
          {projects.map((p) => (
            <div key={p.id} className="ops-card cli-anim" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Layers size={16} color="var(--primary)" />
                  <h2 style={{ fontSize: '17px', fontWeight: 700 }}>{p.name}</h2>
                </div>
                <span className={`badge ${p.status === 'at_risk' ? 'badge-high' : 'badge-resolved'}`}>{p.status.replace('_', ' ')}</span>
              </div>

              <div style={{ padding: '10px 12px', borderRadius: '8px', backgroundColor: 'var(--bg-card-subtle)', fontSize: '12.5px' }}>
                <div style={{ fontSize: '10.5px', fontWeight: 700, color: 'var(--text-subtle)', marginBottom: '3px' }}>
                  BUSINESS SUPPORT PROJECT STATUS
                </div>
                {p.health_summary || 'Active delivery tracking'}
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '12.5px' }}>
                <span>Open: <strong>{p.stats.open}</strong> · Resolved/Closed: <strong>{p.stats.closed}</strong></span>
                <button type="button" className="btn-primary" onClick={() => onRaiseForProject(p.id)}>
                  <Plus size={14} /> Raise Feedback
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <h2 className="cli-anim" style={{ fontSize: '14px', fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-subtle)', marginBottom: '10px' }}>
        Recent Observations & Status Updates
      </h2>
      <div className="ops-card cli-anim" style={{ padding: 0, overflowX: 'auto' }}>
        <table className="ops-table">
          <thead>
            <tr>
              <th>Sl No</th>
              <th>Project</th>
              <th>Module</th>
              <th>Category</th>
              <th>Severity</th>
              <th>Subject</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {tickets.length === 0 && (
              <tr>
                <td colSpan={7} style={{ textAlign: 'center', padding: '24px', color: 'var(--text-subtle)' }}>
                  {isLoading ? 'Loading...' : error ? error.message : 'No observations yet.'}
                </td>
              </tr>
            )}
            {tickets.map((t) => (
              <tr key={t.id} className="clickable" onClick={() => onSelectTicket(t.id)}>
                <td className="font-mono" style={{ fontWeight: 700, color: 'var(--primary)' }}>{t.serial_no}</td>
                <td>{t.project.name}</td>
                <td>{t.module?.name || '—'}</td>
                <td>{t.category?.name || '—'}</td>
                <td><span className={`badge badge-${t.severity}`}>{t.severity}</span></td>
                <td>
                  <div style={{ fontWeight: 600 }}>{t.subject}</div>
                  {t.client_status_note && (
                    <div style={{ fontSize: '11.5px', color: '#22c55e', marginTop: '2px' }}>Update: {t.client_status_note}</div>
                  )}
                </td>
                <td><span className={`badge ${t.status.is_closed ? 'badge-resolved' : 'badge-progress'}`}>{t.status.name}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
