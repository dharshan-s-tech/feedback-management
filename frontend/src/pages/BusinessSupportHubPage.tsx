import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, CheckCircle2, Edit3, FolderGit2, MessageSquareWarning, Save } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { useStaggerEntrance } from '../lib/motion';
import { useSubmit } from '../lib/useSubmit';
import { FormError, QueryCard } from '../components/Feedback';

interface HubProjectCard {
  id: string;
  code: string;
  name: string;
  space_type: 'internal' | 'external';
  client_org_name?: string | null;
  status: string;
  health_summary?: string | null;
  teams: string[];
  metrics: {
    total: number;
    open: number;
    closed: number;
    blocked: number;
    needs_translation: number;
  };
  recent_meetings: Array<{ id: string; title: string; meeting_date: string }>;
}

export const BusinessSupportHubPage: React.FC = () => {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [spaceFilter, setSpaceFilter] = useState<'all' | 'external' | 'internal'>('all');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [summaryDraft, setSummaryDraft] = useState('');
  const [statusDraft, setStatusDraft] = useState('active');

  const { submit, submitting, error, setError } = useSubmit();

  const hubQuery = useQuery({
    queryKey: ['bs-hub'],
    queryFn: () => apiFetch<{ projects: HubProjectCard[] }>('/dashboards/business-support'),
  });

  const projects = (hubQuery.data?.projects || []).filter((p) => spaceFilter === 'all' || p.space_type === spaceFilter);
  const animRef = useStaggerEntrance('.bs-card', [projects.length, spaceFilter]);

  const handleSaveHealth = (projectId: string) =>
    submit(async () => {
      await apiFetch(`/projects/${projectId}`, {
        method: 'PATCH',
        body: JSON.stringify({ health_summary: summaryDraft, status: statusDraft }),
      });
      setEditingId(null);
      await queryClient.invalidateQueries({ queryKey: ['bs-hub'] });
      await queryClient.invalidateQueries({ queryKey: ['projects'] });
    });

  return (
    <div ref={animRef} className="page-canvas">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '20px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '23px', fontWeight: 700 }}>Business Support Visibility Hub</h1>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
            Track all projects and dev teams in real time, translate client requirements, and publish client-ready health summaries.
          </p>
        </div>

        <div style={{ display: 'flex', gap: '6px' }}>
          {(['all', 'external', 'internal'] as const).map((sp) => (
            <button
              key={sp}
              type="button"
              onClick={() => setSpaceFilter(sp)}
              className={spaceFilter === sp ? 'btn-primary' : 'btn-secondary'}
            >
              {sp === 'all' ? 'All Spaces' : sp === 'external' ? 'External (Clients)' : 'Internal (Teams)'}
            </button>
          ))}
        </div>
      </div>

      {!hubQuery.data && <QueryCard query={hubQuery} />}
      {hubQuery.data && projects.length === 0 && (
        <div className="ops-card" style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>No projects to show.</div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(380px, 1fr))', gap: '16px' }}>
        {projects.map((p) => (
          <div key={p.id} className="ops-card bs-card" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                  <span className="font-mono" style={{ fontSize: '11.5px', fontWeight: 700, color: 'var(--primary)' }}>{p.code}</span>
                  <span className={`badge ${p.space_type === 'external' ? 'badge-progress' : 'badge-medium'}`}>
                    {p.space_type.toUpperCase()}
                  </span>
                  <span className={`badge ${p.status === 'at_risk' ? 'badge-critical' : 'badge-resolved'}`}>
                    {p.status.replace('_', ' ')}
                  </span>
                </div>
                <h2 style={{ fontSize: '17px', fontWeight: 700 }}>{p.name}</h2>
                {p.client_org_name && <div style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>Client: {p.client_org_name}</div>}
              </div>
              <button
                type="button"
                className="btn-secondary"
                style={{ padding: '5px 9px', fontSize: '11.5px' }}
                onClick={() => {
                  setError('');
                  setEditingId(p.id);
                  setSummaryDraft(p.health_summary || '');
                  setStatusDraft(p.status);
                }}
              >
                <Edit3 size={12} /> Update Status
              </button>
            </div>

            {/* Metrics Row */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '8px' }}>
              <div style={{ padding: '8px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', textAlign: 'center' }}>
                <div style={{ fontSize: '18px', fontWeight: 700 }}>{p.metrics.open}</div>
                <div style={{ fontSize: '10.5px', color: 'var(--text-subtle)' }}>Open</div>
              </div>
              <div style={{ padding: '8px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', textAlign: 'center' }}>
                <div style={{ fontSize: '18px', fontWeight: 700, color: p.metrics.blocked > 0 ? '#ef4444' : 'inherit' }}>{p.metrics.blocked}</div>
                <div style={{ fontSize: '10.5px', color: 'var(--text-subtle)' }}>Blocked</div>
              </div>
              <div style={{ padding: '8px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', textAlign: 'center' }}>
                <div style={{ fontSize: '18px', fontWeight: 700, color: p.metrics.needs_translation > 0 ? '#f59e0b' : 'inherit' }}>
                  {p.metrics.needs_translation}
                </div>
                <div style={{ fontSize: '10.5px', color: 'var(--text-subtle)' }}>Needs Brief</div>
              </div>
              <div style={{ padding: '8px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', textAlign: 'center' }}>
                <div style={{ fontSize: '18px', fontWeight: 700, color: '#22c55e' }}>{p.metrics.closed}</div>
                <div style={{ fontSize: '10.5px', color: 'var(--text-subtle)' }}>Closed</div>
              </div>
            </div>

            {/* Editable Client Health Summary */}
            {editingId === p.id ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', padding: '10px', borderRadius: '8px', backgroundColor: 'var(--bg-card-subtle)' }}>
                <select value={statusDraft} onChange={(e) => setStatusDraft(e.target.value)} style={{ height: '32px', padding: '0 8px' }}>
                  <option value="active">Active</option>
                  <option value="at_risk">At Risk</option>
                  <option value="on_hold">On Hold</option>
                  <option value="completed">Completed</option>
                </select>
                <textarea rows={2} value={summaryDraft} onChange={(e) => setSummaryDraft(e.target.value)} style={{ padding: '6px 8px', fontSize: '12.5px' }} />
                <FormError message={error} />
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '6px' }}>
                  <button type="button" className="btn-secondary" onClick={() => setEditingId(null)}>Cancel</button>
                  <button type="button" className="btn-primary" disabled={submitting} onClick={() => handleSaveHealth(p.id)}><Save size={12} /> {submitting ? 'Saving...' : 'Save'}</button>
                </div>
              </div>
            ) : (
              <div style={{ fontSize: '12.5px', color: 'var(--text-muted)', padding: '10px', borderRadius: '8px', backgroundColor: 'var(--bg-card-subtle)' }}>
                <strong style={{ display: 'block', fontSize: '11px', color: 'var(--text-subtle)', marginBottom: '2px' }}>
                  CLIENT-FACING STATUS SUMMARY
                </strong>
                {p.health_summary || 'No status summary published yet.'}
              </div>
            )}

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '12px', color: 'var(--text-subtle)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                <FolderGit2 size={13} />
                <span>Teams: {p.teams.join(', ') || 'None assigned'}</span>
              </div>
              <button type="button" className="btn-secondary" style={{ padding: '4px 10px', fontSize: '11.5px' }} onClick={() => navigate(`/feedback?project_id=${p.id}`)}>
                Open Queue →
              </button>
            </div>

            {p.metrics.blocked > 0 && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '11.5px', color: '#ef4444' }}>
                <AlertTriangle size={13} />
                <span>{p.metrics.blocked} blocked ticket(s) need Business Support / Lead attention</span>
              </div>
            )}
            {p.metrics.needs_translation > 0 && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '11.5px', color: '#f59e0b' }}>
                <MessageSquareWarning size={13} />
                <span>{p.metrics.needs_translation} client ticket(s) awaiting BS translation brief</span>
              </div>
            )}
            {p.metrics.blocked === 0 && p.metrics.needs_translation === 0 && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '11.5px', color: '#22c55e' }}>
                <CheckCircle2 size={13} />
                <span>All client requests translated and unblocked</span>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
