import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { FolderPlus, Settings2, X } from 'lucide-react';
import { apiFetch, ProjectItem } from '../lib/api';
import { useModalEntrance, useStaggerEntrance } from '../lib/motion';
import { FormError, QueryCard } from '../components/Feedback';
import { useAuth } from '../context/AuthContext';
import { useSubmit } from '../lib/useSubmit';
import { ProjectManageModal } from '../components/ProjectManageModal';

export const AdminConsolePage: React.FC = () => {
  const queryClient = useQueryClient();
  const canCreate = useAuth().hasPermission('project:create');
  const { submit, submitting, error, setError } = useSubmit();
  const [spaceFilter, setSpaceFilter] = useState<'all' | 'external' | 'internal'>('all');
  const [showNewModal, setShowNewModal] = useState(false);
  const [managingId, setManagingId] = useState<string | null>(null);

  const [pCode, setPCode] = useState('');
  const [pName, setPName] = useState('');
  const [pSpace, setPSpace] = useState<'internal' | 'external'>('external');
  const [pClient, setPClient] = useState('');
  const [pMods, setPMods] = useState('');
  const [pCats, setPCats] = useState('Pain Point, Bug Report, Feature Request');

  const projectsQuery = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });

  const projectsRes = projectsQuery.data;
  // Looked up on every render, so the open window follows changes such as attached teams
  const managingProject = projectsRes?.data.find((p) => p.id === managingId);
  const projects = (projectsRes?.data || []).filter((p) => spaceFilter === 'all' || p.space_type === spaceFilter);
  const animRef = useStaggerEntrance('.adm-anim', [projects.length, spaceFilter]);

  const openNewModal = () => {
    setError('');
    setShowNewModal(true);
  };

  const handleCreateProject = (e: React.FormEvent) => {
    e.preventDefault();
    return submit(async () => {
      await apiFetch('/projects', {
        method: 'POST',
        body: JSON.stringify({
          code: pCode,
          name: pName,
          space_type: pSpace,
          client_org_name: pSpace === 'external' ? pClient : null,
          initial_modules: pMods.split(',').map((s) => s.trim()).filter(Boolean),
          initial_categories: pCats.split(',').map((s) => s.trim()).filter(Boolean),
        }),
      });
      setPCode('');
      setPName('');
      setPClient('');
      setPMods('');
      setShowNewModal(false);
      await projectsQuery.refetch();
      await queryClient.invalidateQueries({ queryKey: ['bs-hub'] });
    });
  };

  return (
    <div ref={animRef} className="page-canvas">
      <div className="adm-anim" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '20px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '23px', fontWeight: 700 }}>Projects & Spaces</h1>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
            Manage Internal and External projects. Click <strong>Manage</strong> on any project to configure its exclusive modules, categories, people, and email alerts.
          </p>
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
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
          {canCreate && (
            <button type="button" onClick={openNewModal} className="btn-primary">
              <FolderPlus size={14} /> New Project
            </button>
          )}
        </div>
      </div>

      {!projectsRes ? (
        <QueryCard query={projectsQuery} />
      ) : projects.length === 0 ? (
        <div className="ops-card adm-anim" style={{ textAlign: 'center', padding: '42px 24px' }}>
          <div style={{ fontSize: '16px', fontWeight: 700, marginBottom: '6px' }}>No projects yet</div>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)', marginBottom: '16px' }}>
            Create your first External (client) or Internal (team) project to start adding modules and assigning teams.
          </p>
          {canCreate && (
            <button type="button" onClick={openNewModal} className="btn-primary">
              <FolderPlus size={14} /> Create First Project
            </button>
          )}
        </div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(330px, 1fr))', gap: '16px' }}>
          {projects.map((p) => (
            <div key={p.id} className="ops-card adm-anim" style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '7px', marginBottom: '4px' }}>
                    <span className="font-mono" style={{ fontSize: '11.5px', fontWeight: 700, color: 'var(--primary)' }}>{p.code}</span>
                    <span className={`badge ${p.space_type === 'external' ? 'badge-progress' : 'badge-medium'}`}>
                      {p.space_type.toUpperCase()}
                    </span>
                  </div>
                  <h2 style={{ fontSize: '17px', fontWeight: 700 }}>{p.name}</h2>
                  {p.client_org_name && <div style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>{p.client_org_name}</div>}
                </div>

                <button type="button" onClick={() => setManagingId(p.id)} className="btn-secondary" style={{ padding: '5px 10px', fontSize: '12px' }}>
                  <Settings2 size={13} /> Manage
                </button>
              </div>

              <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                Teams: <strong>{p.teams.map((t) => t.name).join(', ') || 'None yet'}</strong>
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px', paddingTop: '10px', borderTop: '1px solid var(--border-subtle)' }}>
                <span>Open: <strong>{p.stats.open}</strong> · Blocked: <strong style={{ color: p.stats.blocked > 0 ? 'var(--urgent-dot)' : 'inherit' }}>{p.stats.blocked}</strong></span>
                <span style={{ color: 'var(--text-subtle)' }}>{p.stats.closed} closed</span>
              </div>
            </div>
          ))}
        </div>
      )}

      {showNewModal && (
        <NewProjectModal
          pCode={pCode} setPCode={setPCode}
          pName={pName} setPName={setPName}
          pSpace={pSpace} setPSpace={setPSpace}
          pClient={pClient} setPClient={setPClient}
          pMods={pMods} setPMods={setPMods}
          pCats={pCats} setPCats={setPCats}
          onClose={() => setShowNewModal(false)}
          onSubmit={handleCreateProject}
          submitting={submitting}
          error={error}
        />
      )}

      {managingProject && (
        <ProjectManageModal
          project={managingProject}
          onClose={() => setManagingId(null)}
        />
      )}
    </div>
  );
};

const NewProjectModal: React.FC<{
  pCode: string; setPCode: (v: string) => void;
  pName: string; setPName: (v: string) => void;
  pSpace: 'internal' | 'external'; setPSpace: (v: 'internal' | 'external') => void;
  pClient: string; setPClient: (v: string) => void;
  pMods: string; setPMods: (v: string) => void;
  pCats: string; setPCats: (v: string) => void;
  onClose: () => void;
  onSubmit: (e: React.FormEvent) => void;
  submitting: boolean;
  error: string;
}> = ({ pCode, setPCode, pName, setPName, pSpace, setPSpace, pClient, setPClient, pMods, setPMods, pCats, setPCats, onClose, onSubmit, submitting, error }) => {
  const modalRef = useModalEntrance();
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div ref={modalRef} className="modal-content" onClick={(e) => e.stopPropagation()} style={{ maxWidth: '520px', padding: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
          <h2 style={{ fontSize: '18px', fontWeight: 700 }}>Create New Project</h2>
          <button aria-label="Close" type="button" onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer' }}><X size={18} /></button>
        </div>
        <form onSubmit={onSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '12px', fontSize: '13px' }}>
          <div style={{ display: 'grid', gridTemplateColumns: '130px 1fr', gap: '10px' }}>
            <div>
              <label style={{ fontSize: '11px', color: 'var(--text-subtle)', display: 'block', marginBottom: '3px' }}>Code</label>
              <input type="text" required value={pCode} onChange={(e) => setPCode(e.target.value)} placeholder="e.g. CAG" style={{ width: '100%', height: '36px', padding: '0 10px' }} />
            </div>
            <div>
              <label style={{ fontSize: '11px', color: 'var(--text-subtle)', display: 'block', marginBottom: '3px' }}>Project Name</label>
              <input type="text" required value={pName} onChange={(e) => setPName(e.target.value)} placeholder="e.g. CAG Website" style={{ width: '100%', height: '36px', padding: '0 10px' }} />
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
            <div>
              <label style={{ fontSize: '11px', color: 'var(--text-subtle)', display: 'block', marginBottom: '3px' }}>Space</label>
              <select value={pSpace} onChange={(e) => setPSpace(e.target.value as any)} style={{ width: '100%', height: '36px', padding: '0 8px' }}>
                <option value="external">External (Client Project)</option>
                <option value="internal">Internal (Team Project)</option>
              </select>
            </div>
            <div>
              <label style={{ fontSize: '11px', color: 'var(--text-subtle)', display: 'block', marginBottom: '3px' }}>Client Org (if External)</label>
              <input type="text" disabled={pSpace === 'internal'} value={pClient} onChange={(e) => setPClient(e.target.value)} placeholder="Optional client name" style={{ width: '100%', height: '36px', padding: '0 10px' }} />
            </div>
          </div>

          <div>
            <label style={{ fontSize: '11px', color: 'var(--text-subtle)', display: 'block', marginBottom: '3px' }}>Initial Exclusive Modules (comma-separated)</label>
            <input type="text" value={pMods} onChange={(e) => setPMods(e.target.value)} placeholder="e.g. Checkout, Login, Map Grid" style={{ width: '100%', height: '36px', padding: '0 10px' }} />
          </div>

          <div>
            <label style={{ fontSize: '11px', color: 'var(--text-subtle)', display: 'block', marginBottom: '3px' }}>Initial Exclusive Categories (comma-separated)</label>
            <input type="text" value={pCats} onChange={(e) => setPCats(e.target.value)} style={{ width: '100%', height: '36px', padding: '0 10px' }} />
          </div>

          <FormError message={error} />
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginTop: '6px' }}>
            <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={submitting} className="btn-primary">{submitting ? 'Creating...' : 'Create Project'}</button>
          </div>
        </form>
      </div>
    </div>
  );
};
