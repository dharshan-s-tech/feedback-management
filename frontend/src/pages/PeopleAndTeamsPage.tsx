import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { UserPlus, Users, X } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { useAuthConfig } from '../lib/authConfig';
import { useSubmit } from '../lib/useSubmit';
import { FormError } from '../components/Feedback';
import { useModalEntrance, useStaggerEntrance } from '../lib/motion';

interface UserRow {
  id: string;
  name: string;
  username?: string | null;
  email: string;
  seniority: string;
  reports_to_name?: string | null;
  active_tickets: number;
  is_active: boolean;
  role: { id: string; slug: string; name: string; dashboard_archetype: string };
}

interface TeamRow {
  id: string;
  name: string;
  team_type: string;
  members: Array<{ user_id: string; name: string; team_role: string }>;
}

export const PeopleAndTeamsPage: React.FC = () => {
  const [tab, setTab] = useState<'users' | 'teams'>('users');
  const [showAddUser, setShowAddUser] = useState(false);
  const [showAddTeam, setShowAddTeam] = useState(false);
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');

  const { data: usersRes, refetch: refetchUsers, error: usersError } = useQuery({
    queryKey: ['rbac-users', 'all'],
    queryFn: () => apiFetch<{ data: UserRow[] }>('/rbac/users?include_inactive=true'),
  });
  const { data: teamsRes, refetch: refetchTeams, error: teamsError } = useQuery({
    queryKey: ['rbac-teams'],
    queryFn: () => apiFetch<{ data: TeamRow[] }>('/rbac/teams'),
  });
  const { data: rolesRes } = useQuery({
    queryKey: ['rbac-roles'],
    queryFn: () => apiFetch<{ data: Array<{ id: string; name: string }> }>('/rbac/roles'),
  });

  const shownError = error || usersError?.message || teamsError?.message;
  const users = usersRes?.data || [];
  const teams = teamsRes?.data || [];
  const roles = rolesRes?.data || [];
  const pendingUsers = users.filter((u) => !u.is_active);
  const animRef = useStaggerEntrance('.ppl-anim', [tab]);

  const handleToggleActive = async (userId: string, activate: boolean) => {
    setError('');
    try {
      await apiFetch(`/rbac/users/${userId}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: activate }),
      });
      await refetchUsers();
      setMsg(activate ? 'Account approved and activated.' : 'Account deactivated.');
    } catch (err: any) {
      setError(err.message || 'Update failed');
    }
  };

  const handleResetPassword = async (u: UserRow) => {
    if (!window.confirm(`Reset the password of ${u.name}? They will be signed out everywhere.`)) return;
    setError('');
    try {
      const res = await apiFetch<{ temporary_password: string }>(`/rbac/users/${u.id}/reset-password`, { method: 'POST' });
      setMsg(`Temporary password for ${u.email} (shown once): ${res.temporary_password}`);
    } catch (err: any) {
      setError(err.message || 'Reset failed');
    }
  };

  return (
    <div ref={animRef} className="page-canvas">
      <div className="ppl-anim" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '18px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '23px', fontWeight: 700 }}>People & Teams</h1>
          <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
            Approve registered staff, manage reporting hierarchy, and organize developer & support teams.
          </p>
        </div>

        <div style={{ display: 'flex', gap: '8px' }}>
          <button type="button" onClick={() => setTab('users')} className={tab === 'users' ? 'btn-primary' : 'btn-secondary'}>
            Users ({users.length})
          </button>
          <button type="button" onClick={() => setTab('teams')} className={tab === 'teams' ? 'btn-primary' : 'btn-secondary'}>
            <Users size={14} /> Teams ({teams.length})
          </button>
          <button type="button" onClick={() => (tab === 'users' ? setShowAddUser(true) : setShowAddTeam(true))} className="btn-primary">
            <UserPlus size={14} /> {tab === 'users' ? 'Add User' : 'New Team'}
          </button>
        </div>
      </div>

      {shownError && (
        <div role="alert" className="ops-card" style={{ marginBottom: '14px', padding: '10px 14px', color: 'var(--urgent-text)', fontSize: '12.5px', fontWeight: 600 }}>
          {shownError}
        </div>
      )}

      {msg && (
        <div className="ops-card ppl-anim" style={{ marginBottom: '14px', padding: '10px 14px', borderColor: 'var(--resolved-dot)', fontSize: '12.5px', fontWeight: 600 }}>
          ✓ {msg}
        </div>
      )}

      {pendingUsers.length > 0 && (
        <div className="ops-card ppl-anim" style={{ marginBottom: '16px', borderColor: 'var(--high-dot)' }}>
          <div style={{ fontWeight: 700, fontSize: '13.5px', marginBottom: '8px', color: 'var(--high-text)' }}>
            Pending Staff Registrations ({pendingUsers.length})
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {pendingUsers.map((u) => (
              <div key={u.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 10px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)' }}>
                <span style={{ fontSize: '13px' }}>
                  <strong>{u.name}</strong> ({u.email}) — requested <strong>{u.role.name}</strong>
                </span>
                <button type="button" onClick={() => handleToggleActive(u.id, true)} className="btn-primary" style={{ padding: '4px 12px', fontSize: '12px' }}>
                  Approve & Activate
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'users' ? (
        <div className="ops-card ppl-anim" style={{ padding: 0, overflowX: 'auto' }}>
          <table className="ops-table">
            <thead>
              <tr><th>Name</th><th>User ID</th><th>Email</th><th>Role</th><th>Seniority</th><th>Reports To</th><th>Status</th><th>Active Tickets</th><th></th></tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td style={{ fontWeight: 600 }}>{u.name}</td>
                  <td className="font-mono" style={{ fontSize: '12px', color: 'var(--text-muted)' }}>{u.username || '—'}</td>
                  <td>{u.email}</td>
                  <td><span className="badge badge-progress">{u.role.name}</span></td>
                  <td>{u.seniority}</td>
                  <td>{u.reports_to_name || '—'}</td>
                  <td><span className={`badge ${u.is_active ? 'badge-resolved' : 'badge-high'}`}>{u.is_active ? 'Active' : 'Pending'}</span></td>
                  <td className="font-mono">{u.active_tickets}</td>
                  <td>
                    {u.role.slug !== 'super_admin' && (
                      <div style={{ display: 'flex', gap: '6px' }}>
                        <button type="button" onClick={() => handleToggleActive(u.id, !u.is_active)} className="btn-secondary" style={{ padding: '3px 9px', fontSize: '11.5px' }}>
                          {u.is_active ? 'Deactivate' : 'Activate'}
                        </button>
                        <button type="button" onClick={() => handleResetPassword(u)} className="btn-secondary" style={{ padding: '3px 9px', fontSize: '11.5px' }}>
                          Reset password
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="ops-card ppl-anim" style={{ padding: 0 }}>
          <table className="ops-table">
            <thead><tr><th>Team Name</th><th>Type</th><th>Members</th></tr></thead>
            <tbody>
              {teams.length === 0 ? (
                <tr><td colSpan={3} style={{ textAlign: 'center', padding: '24px', color: 'var(--text-subtle)' }}>No teams created yet.</td></tr>
              ) : (
                teams.map((t) => (
                  <tr key={t.id}>
                    <td style={{ fontWeight: 600 }}>{t.name}</td>
                    <td><span className="badge badge-medium">{t.team_type}</span></td>
                    <td>{t.members.map((m) => m.name).join(', ') || '—'}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}

      {showAddUser && (
        <AddUserModal
          roles={roles}
          managers={users.filter((u) => u.is_active && u.role.dashboard_archetype !== 'client')}
          onClose={() => setShowAddUser(false)}
          onCreated={async (temporaryPassword) => {
            await refetchUsers();
            setShowAddUser(false);
            setMsg(temporaryPassword ? `User added. Temporary password (shown once): ${temporaryPassword}` : 'User added.');
          }}
        />
      )}

      {showAddTeam && (
        <AddTeamModal
          staff={users.filter((u) => u.is_active && u.role.dashboard_archetype !== 'client')}
          onClose={() => setShowAddTeam(false)}
          onCreated={async () => {
            await refetchTeams();
            setShowAddTeam(false);
            setMsg('Team created.');
          }}
        />
      )}
    </div>
  );
};

const AddUserModal: React.FC<{
  roles: Array<{ id: string; name: string }>;
  managers: UserRow[];
  onClose: () => void;
  onCreated: (temporaryPassword?: string | null) => Promise<void>;
}> = ({ roles, managers, onClose, onCreated }) => {
  const modalRef = useModalEntrance();
  const [name, setName] = useState('');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const { submit, submitting, error } = useSubmit();
  const minLength = useAuthConfig().data?.password_min_length ?? 10;
  const [roleId, setRoleId] = useState(roles[0]?.id || '');
  const [seniority, setSeniority] = useState('junior');
  const [reportsTo, setReportsTo] = useState('');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await submit(async () => {
      const res = await apiFetch<{ temporary_password?: string | null }>('/rbac/users', {
        method: 'POST',
        body: JSON.stringify({
          name,
          username: username.trim() || undefined,
          email,
          password: password || undefined,
          role_id: roleId || roles[0]?.id,
          seniority,
          reports_to_id: reportsTo || null,
        }),
      });
      await onCreated(res.temporary_password);
    });
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div ref={modalRef} className="modal-content" onClick={(e) => e.stopPropagation()} style={{ maxWidth: '460px', padding: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
          <h2 style={{ fontSize: '18px', fontWeight: 700 }}>Add User</h2>
          <button aria-label="Close" type="button" onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer' }}><X size={18} /></button>
        </div>
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '10px', fontSize: '13px' }}>
          <input type="text" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Full Name" style={{ height: '36px', padding: '0 10px' }} />
          <input type="text" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="User ID (optional login username)" style={{ height: '36px', padding: '0 10px' }} />
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email" style={{ height: '36px', padding: '0 10px' }} />
          <input type="password" autoComplete="new-password" minLength={minLength} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Initial password (blank = generate one)" style={{ height: '36px', padding: '0 10px' }} />
          <select value={roleId} onChange={(e) => setRoleId(e.target.value)} style={{ height: '36px', padding: '0 8px' }}>
            {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
            <select value={seniority} onChange={(e) => setSeniority(e.target.value)} style={{ height: '36px', padding: '0 8px' }}>
              <option value="lead">Lead</option>
              <option value="senior">Senior</option>
              <option value="junior">Junior</option>
              <option value="na">N/A</option>
            </select>
            <select value={reportsTo} onChange={(e) => setReportsTo(e.target.value)} style={{ height: '36px', padding: '0 8px' }}>
              <option value="">Reports to (Top)</option>
              {managers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </select>
          </div>
          <FormError message={error} />
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginTop: '6px' }}>
            <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={submitting} className="btn-primary">{submitting ? 'Creating...' : 'Create User'}</button>
          </div>
        </form>
      </div>
    </div>
  );
};

const AddTeamModal: React.FC<{
  staff: UserRow[];
  onClose: () => void;
  onCreated: () => Promise<void>;
}> = ({ staff, onClose, onCreated }) => {
  const modalRef = useModalEntrance();
  const [name, setName] = useState('');
  const [teamType, setTeamType] = useState('developer');
  const [memberIds, setMemberIds] = useState<string[]>([]);

  const { submit, submitting, error } = useSubmit();

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    return submit(async () => {
      await apiFetch('/rbac/teams', {
        method: 'POST',
        body: JSON.stringify({ name, team_type: teamType, member_user_ids: memberIds }),
      });
      await onCreated();
    });
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div ref={modalRef} className="modal-content" onClick={(e) => e.stopPropagation()} style={{ maxWidth: '460px', padding: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
          <h2 style={{ fontSize: '18px', fontWeight: 700 }}>Create Team</h2>
          <button aria-label="Close" type="button" onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer' }}><X size={18} /></button>
        </div>
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '10px', fontSize: '13px' }}>
          <input type="text" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Team Name (e.g. Web Squad)" style={{ height: '36px', padding: '0 10px' }} />
          <select value={teamType} onChange={(e) => setTeamType(e.target.value)} style={{ height: '36px', padding: '0 8px' }}>
            <option value="developer">Developer Team</option>
            <option value="business_support">Business Support Team</option>
            <option value="qa">QA Team</option>
            <option value="admin">Admin Team</option>
          </select>
          <div style={{ maxHeight: '160px', overflowY: 'auto', padding: '8px', borderRadius: '6px', backgroundColor: 'var(--bg-card-subtle)', display: 'flex', flexDirection: 'column', gap: '6px' }}>
            {staff.map((u) => (
              <label key={u.id} style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12.5px' }}>
                <input
                  type="checkbox"
                  checked={memberIds.includes(u.id)}
                  onChange={() => setMemberIds((prev) => (prev.includes(u.id) ? prev.filter((id) => id !== u.id) : [...prev, u.id]))}
                />
                <span>{u.name} ({u.role.name})</span>
              </label>
            ))}
          </div>
          <FormError message={error} />
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginTop: '6px' }}>
            <button type="button" onClick={onClose} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={submitting} className="btn-primary">{submitting ? 'Creating...' : 'Create Team'}</button>
          </div>
        </form>
      </div>
    </div>
  );
};
