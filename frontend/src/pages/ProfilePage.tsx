import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import {
  User as UserIcon,
  Shield,
  Briefcase,
  CheckCircle2,
  AlertCircle,
  KeyRound,
  Bell,
  Clock,
  Sun,
  Moon,
  FolderKanban,
  Users,
} from 'lucide-react';
import { apiFetch, ProjectItem, UserProfile } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useAuthConfig } from '../lib/authConfig';
import { useStaggerEntrance } from '../lib/motion';

interface StaffOption {
  id: string;
  name: string;
  email: string;
  role: { name: string; dashboard_archetype: string };
}

type AvailabilityOption = {
  value: UserProfile['availability'];
  label: string;
  desc: string;
  dotColor: string;
};

const AVAILABILITY_OPTIONS: AvailabilityOption[] = [
  {
    value: 'available',
    label: 'Available',
    desc: 'Active & ready for ticket assignments',
    dotColor: 'var(--resolved-dot)',
  },
  {
    value: 'on_break',
    label: 'On Break',
    desc: 'Stepped away briefly during shift',
    dotColor: 'var(--high-dot)',
  },
  {
    value: 'offline',
    label: 'Offline',
    desc: 'Signed off / outside working hours',
    dotColor: 'var(--low-dot)',
  },
  {
    value: 'on_leave',
    label: 'On Leave',
    desc: 'Planned leave — route tickets to backup',
    dotColor: 'var(--urgent-dot)',
  },
];

const SHIFT_PRESETS = [
  'Standard',
  'Morning (08:00–17:00)',
  'Afternoon (13:00–22:00)',
  'Night / On-Call',
  'Flexible',
];

const TIMEZONE_OPTIONS = [
  'Asia/Kolkata',
  'UTC',
  'Europe/London',
  'America/New_York',
  'America/Los_Angeles',
  'Asia/Singapore',
  'Australia/Sydney',
];

const ProfileInner: React.FC<{ user: UserProfile }> = ({ user }) => {
  const { theme, toggleTheme, updateProfile } = useAuth();
  const navigate = useNavigate();

  const [tab, setTab] = useState<'profile' | 'security' | 'access'>('profile');

  // Personal & work info state
  const [name, setName] = useState(user.name);
  const [username, setUsername] = useState(user.username || '');
  const [email, setEmail] = useState(user.email);
  const [emailPassword, setEmailPassword] = useState('');
  const emailChanged = email.trim().toLowerCase() !== user.email;
  const [availability, setAvailability] = useState<UserProfile['availability']>(user.availability);
  const [shift, setShift] = useState(user.shift || 'Standard');
  const [backupAssigneeId, setBackupAssigneeId] = useState(user.backup_assignee_id || '');
  const [jobTitle, setJobTitle] = useState(user.preferences?.profile?.job_title || '');
  const [phone, setPhone] = useState(user.preferences?.profile?.phone || '');
  const [timezone, setTimezone] = useState(user.preferences?.profile?.timezone || 'Asia/Kolkata');
  const [statusNote, setStatusNote] = useState(user.preferences?.profile?.status_note || '');

  // Notification preferences
  const [notifyOnAssign, setNotifyOnAssign] = useState(user.preferences?.notify_on_assign ?? true);
  const [notifyOnStatusChange, setNotifyOnStatusChange] = useState(
    user.preferences?.notify_on_status_change ?? true
  );

  // Feedback banners
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileFeedback, setProfileFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  // Password form state
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [savingPassword, setSavingPassword] = useState(false);
  const minLength = useAuthConfig().data?.password_min_length ?? 10;
  const [passwordFeedback, setPasswordFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const isClient = user.role.dashboard_archetype === 'client';

  const { data: usersRes } = useQuery({
    queryKey: ['rbac-users-profile-lookup'],
    queryFn: () => apiFetch<{ data: StaffOption[] }>('/rbac/users'),
    enabled: !isClient,
  });

  const { data: projectsRes } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });

  const backupCandidates = (usersRes?.data || []).filter(
    (u) => u.id !== user.id && u.role.dashboard_archetype !== 'client'
  );
  const projects = projectsRes?.data || [];

  const ref = useStaggerEntrance('.profile-anim', [tab]);

  const handleAvailabilityPick = async (next: UserProfile['availability']) => {
    setAvailability(next);
    setProfileFeedback(null);
    try {
      await updateProfile({ availability: next });
      const label = AVAILABILITY_OPTIONS.find((o) => o.value === next)?.label || next;
      setProfileFeedback({ type: 'ok', text: `Availability updated to ${label}.` });
    } catch (err) {
      setAvailability(user.availability);
      setProfileFeedback({
        type: 'err',
        text: err instanceof Error ? err.message : 'Failed to update availability.',
      });
    }
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setProfileFeedback(null);
    setSavingProfile(true);
    try {
      const updated = await updateProfile({
        name: name.trim(),
        username: username.trim() || undefined,
        email: email.trim(),
        current_password: emailChanged ? emailPassword : undefined,
        availability,
        shift: shift.trim() || 'Standard',
        backup_assignee_id: backupAssigneeId,
        job_title: jobTitle,
        phone,
        timezone,
        status_note: statusNote,
      });
      setName(updated.name);
      setUsername(updated.username || '');
      setEmail(updated.email);
      setEmailPassword('');
      setAvailability(updated.availability);
      setProfileFeedback({ type: 'ok', text: updated.email_pending
          ? `Saved. Open the link we sent to ${updated.email_pending} to finish changing your email.`
          : 'Profile information saved successfully.',
      });
    } catch (err) {
      setProfileFeedback({
        type: 'err',
        text: err instanceof Error ? err.message : 'Could not save profile changes.',
      });
    } finally {
      setSavingProfile(false);
    }
  };

  const handleSavePreferences = async () => {
    setProfileFeedback(null);
    setSavingProfile(true);
    try {
      await updateProfile({
        notify_on_assign: notifyOnAssign,
        notify_on_status_change: notifyOnStatusChange,
      });
      setProfileFeedback({ type: 'ok', text: 'Notification preferences updated.' });
    } catch (err) {
      setProfileFeedback({
        type: 'err',
        text: err instanceof Error ? err.message : 'Failed to update preferences.',
      });
    } finally {
      setSavingProfile(false);
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPasswordFeedback(null);
    if (newPassword.length < minLength) {
      setPasswordFeedback({ type: 'err', text: `New password must be at least ${minLength} characters.` });
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordFeedback({ type: 'err', text: 'New password and confirmation do not match.' });
      return;
    }
    setSavingPassword(true);
    try {
      await apiFetch('/auth/change-password', {
        method: 'POST',
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPasswordFeedback({ type: 'ok', text: 'Password updated cleanly.' });
    } catch (err) {
      setPasswordFeedback({
        type: 'err',
        text: err instanceof Error ? err.message : 'Password update failed.',
      });
    } finally {
      setSavingPassword(false);
    }
  };

  const currentAvailMeta =
    AVAILABILITY_OPTIONS.find((o) => o.value === user.availability) || AVAILABILITY_OPTIONS[0];

  return (
    <div ref={ref} className="page-canvas" style={{ maxWidth: '1080px' }}>
      {/* Header Summary Card */}
      <div
        className="ops-card profile-anim"
        style={{
          marginBottom: '20px',
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '18px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '16px', minWidth: 0 }}>
          <div
            style={{
              width: '64px',
              height: '64px',
              borderRadius: '50%',
              backgroundColor: 'var(--bg-sidebar-active)',
              color: 'var(--text-on-dark)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: '22px',
              fontWeight: 700,
              position: 'relative',
              flexShrink: 0,
              boxShadow: 'var(--shadow-sm)',
            }}
          >
            {user.initials}
            <span
              style={{
                position: 'absolute',
                bottom: '2px',
                right: '2px',
                width: '14px',
                height: '14px',
                borderRadius: '50%',
                border: '2.5px solid var(--bg-card)',
                backgroundColor: currentAvailMeta.dotColor,
              }}
            />
          </div>

          <div style={{ minWidth: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
              <h1 style={{ fontSize: '22px', fontWeight: 700 }}>{user.name}</h1>
              <span className="badge badge-progress">{user.role.name}</span>
              {user.seniority !== 'na' && (
                <span className="badge badge-medium" style={{ textTransform: 'capitalize' }}>
                  {user.seniority}
                </span>
              )}
            </div>
            <div style={{ fontSize: '13px', color: 'var(--text-muted)', marginTop: '3px' }}>
              {user.preferences?.profile?.job_title ? `${user.preferences.profile.job_title} · ` : ''}
              {user.username ? `@${user.username} · ` : ''}
              {user.email}
            </div>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
                flexWrap: 'wrap',
                fontSize: '12px',
                color: 'var(--text-subtle)',
                marginTop: '6px',
              }}
            >
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
                <span
                  style={{
                    width: '8px',
                    height: '8px',
                    borderRadius: '50%',
                    backgroundColor: currentAvailMeta.dotColor,
                  }}
                />
                <strong>{currentAvailMeta.label}</strong>
              </span>
              <span>· Shift: {user.shift || 'Standard'}</span>
              {user.preferences?.profile?.status_note && (
                <span>· "{user.preferences.profile.status_note}"</span>
              )}
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <button
            type="button"
            className="btn-secondary"
            onClick={toggleTheme}
            title="Switch Light / Dark Appearance"
          >
            {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />}
            <span>{theme === 'dark' ? 'Warm Beige' : 'Espresso Dark'}</span>
          </button>
        </div>
      </div>

      {/* Section Tabs */}
      <div className="profile-anim" style={{ display: 'flex', gap: '8px', marginBottom: '18px', flexWrap: 'wrap' }}>
        <button
          type="button"
          className={tab === 'profile' ? 'btn-primary' : 'btn-secondary'}
          onClick={() => {
            setTab('profile');
            setProfileFeedback(null);
          }}
        >
          <UserIcon size={14} />
          <span>Profile & Availability</span>
        </button>
        <button
          type="button"
          className={tab === 'security' ? 'btn-primary' : 'btn-secondary'}
          onClick={() => {
            setTab('security');
            setProfileFeedback(null);
            setPasswordFeedback(null);
          }}
        >
          <Shield size={14} />
          <span>Security & Preferences</span>
        </button>
        <button
          type="button"
          className={tab === 'access' ? 'btn-primary' : 'btn-secondary'}
          onClick={() => setTab('access')}
        >
          <Briefcase size={14} />
          <span>Role, Teams & Projects</span>
        </button>
      </div>

      {tab === 'profile' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
          {profileFeedback && (
            <div
              className="ops-card profile-anim"
              style={{
                padding: '10px 14px',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                fontSize: '13px',
                backgroundColor: profileFeedback.type === 'ok' ? 'var(--resolved-bg)' : 'var(--urgent-bg)',
                color: profileFeedback.type === 'ok' ? 'var(--resolved-text)' : 'var(--urgent-text)',
                borderColor: 'transparent',
              }}
            >
              {profileFeedback.type === 'ok' ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
              <span>{profileFeedback.text}</span>
            </div>
          )}

          {/* Availability Status Selector */}
          <div className="ops-card profile-anim" style={{ padding: '22px 24px' }}>
            <div style={{ marginBottom: '14px' }}>
              <h2 style={{ fontSize: '16px', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Clock size={16} color="var(--primary)" />
                <span>Availability Status</span>
              </h2>
              <p style={{ fontSize: '13px', color: 'var(--text-subtle)', marginTop: '3px' }}>
                Choose your current working state here. Your sidebar badge updates automatically without accidental clicks.
              </p>
            </div>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
                gap: '12px',
              }}
            >
              {AVAILABILITY_OPTIONS.map((opt) => {
                const selected = availability === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => handleAvailabilityPick(opt.value)}
                    style={{
                      textAlign: 'left',
                      padding: '15px 16px',
                      borderRadius: '10px',
                      border: selected ? '1.5px solid var(--primary)' : '1.5px solid var(--border-subtle)',
                      backgroundColor: selected ? 'var(--primary-subtle)' : 'var(--bg-card-subtle)',
                      cursor: 'pointer',
                      transition: 'border-color 0.15s ease, background-color 0.15s ease',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '7px', fontWeight: 700, fontSize: '13.5px' }}>
                        <span
                          style={{
                            width: '9px',
                            height: '9px',
                            borderRadius: '50%',
                            backgroundColor: opt.dotColor,
                          }}
                        />
                        {opt.label}
                      </span>
                      {selected && (
                        <span style={{ fontSize: '11px', fontWeight: 700, color: 'var(--primary)' }}>ACTIVE</span>
                      )}
                    </div>
                    <div style={{ fontSize: '12px', color: 'var(--text-subtle)', marginTop: '5px' }}>
                      {opt.desc}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Personal & Work Information Form */}
          <form onSubmit={handleSaveProfile} className="ops-card profile-anim" style={{ padding: '24px' }}>
            <h2 style={{ fontSize: '16px', fontWeight: 700, marginBottom: '4px' }}>Profile Information</h2>
            <p style={{ fontSize: '13px', color: 'var(--text-subtle)', marginBottom: '20px' }}>
              Keep your identity, contact handle, shift schedule, and backup coverage up to date.
            </p>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
                gap: '18px 22px',
              }}
            >
              <div>
                <label className="ops-label">Full Name *</label>
                <input
                  className="ops-input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                  minLength={2}
                />
              </div>

              <div>
                <label className="ops-label">User ID (Login Username)</label>
                <input
                  className="ops-input font-mono"
                  placeholder="e.g. akilan.m (3–64 lowercase chars)"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  minLength={3}
                  maxLength={64}
                />
              </div>

              <div>
                <label className="ops-label">Work Email (Login Email) *</label>
                <input
                  type="email"
                  className="ops-input"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </div>

              {emailChanged && (
                <div>
                  <label className="ops-label" htmlFor="email-password">Current Password (to change the email) *</label>
                  <input
                    id="email-password"
                    type="password"
                    className="ops-input"
                    autoComplete="current-password"
                    value={emailPassword}
                    onChange={(e) => setEmailPassword(e.target.value)}
                    required
                  />
                </div>
              )}

              <div>
                <label className="ops-label">Job Title / Focus</label>
                <input
                  className="ops-input"
                  placeholder="e.g. Backend Lead, Business Support SPOC"
                  value={jobTitle}
                  onChange={(e) => setJobTitle(e.target.value)}
                />
              </div>

              <div>
                <label className="ops-label">Phone / Contact Handle</label>
                <input
                  className="ops-input"
                  placeholder="e.g. +91 98765 43210 or @slack-handle"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                />
              </div>

              <div>
                <label className="ops-label">Timezone</label>
                <select
                  className="ops-select"
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                >
                  {TIMEZONE_OPTIONS.map((tz) => (
                    <option key={tz} value={tz}>
                      {tz}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="ops-label">Shift Schedule</label>
                <select
                  className="ops-select"
                  value={SHIFT_PRESETS.includes(shift) ? shift : 'custom'}
                  onChange={(e) => {
                    if (e.target.value !== 'custom') setShift(e.target.value);
                  }}
                >
                  {SHIFT_PRESETS.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                  {!SHIFT_PRESETS.includes(shift) && <option value="custom">{shift}</option>}
                </select>
              </div>

              {!isClient && (
                <div>
                  <label className="ops-label">Backup / Handoff Assignee</label>
                  <select
                    className="ops-select"
                    value={backupAssigneeId}
                    onChange={(e) => setBackupAssigneeId(e.target.value)}
                  >
                    <option value="">None configured</option>
                    {backupCandidates.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.name} ({u.role.name})
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div style={{ gridColumn: '1 / -1' }}>
                <label className="ops-label">Status Note (visible on your profile)</label>
                <input
                  className="ops-input"
                  placeholder="e.g. Reviewing CAG release tickets until 4 PM"
                  value={statusNote}
                  onChange={(e) => setStatusNote(e.target.value)}
                  maxLength={160}
                />
              </div>
            </div>

            <div style={{ marginTop: '22px', display: 'flex', justifyContent: 'flex-end', gap: '10px' }}>
              <button type="submit" className="btn-primary" style={{ padding: '10px 20px', fontSize: '13.5px' }} disabled={savingProfile}>
                {savingProfile ? 'Saving...' : 'Save Profile Changes'}
              </button>
            </div>
          </form>
        </div>
      )}

      {tab === 'security' && (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))',
            gap: '18px',
          }}
        >
          {/* Change Password */}
          <form onSubmit={handleChangePassword} className="ops-card profile-anim" style={{ padding: '24px' }}>
            <h2 style={{ fontSize: '16px', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '8px' }}>
              <KeyRound size={16} color="var(--primary)" />
              <span>Change Password</span>
            </h2>
            <p style={{ fontSize: '13px', color: 'var(--text-subtle)', margin: '4px 0 18px' }}>
              Use at least {minLength} characters. Other devices will be signed out. Password updates are recorded in the workspace audit log.
            </p>

            {passwordFeedback && (
              <div
                style={{
                  padding: '9px 12px',
                  borderRadius: 'var(--radius-md)',
                  marginBottom: '12px',
                  fontSize: '12.5px',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '7px',
                  backgroundColor: passwordFeedback.type === 'ok' ? 'var(--resolved-bg)' : 'var(--urgent-bg)',
                  color: passwordFeedback.type === 'ok' ? 'var(--resolved-text)' : 'var(--urgent-text)',
                }}
              >
                {passwordFeedback.type === 'ok' ? <CheckCircle2 size={15} /> : <AlertCircle size={15} />}
                <span>{passwordFeedback.text}</span>
              </div>
            )}

            <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
              <div>
                <label className="ops-label">Current Password</label>
                <input
                  type="password"
                  className="ops-input"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  required
                />
              </div>
              <div>
                <label className="ops-label">New Password</label>
                <input
                  type="password"
                  className="ops-input"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  minLength={minLength}
                  required
                />
              </div>
              <div>
                <label className="ops-label">Confirm New Password</label>
                <input
                  type="password"
                  className="ops-input"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  minLength={minLength}
                  required
                />
              </div>
            </div>

            <div style={{ marginTop: '20px', display: 'flex', justifyContent: 'flex-end' }}>
              <button type="submit" className="btn-primary" style={{ padding: '10px 20px', fontSize: '13.5px' }} disabled={savingPassword}>
                {savingPassword ? 'Updating...' : 'Update Password'}
              </button>
            </div>
          </form>

          {/* Preferences */}
          <div className="ops-card profile-anim" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
            <div>
              <h2 style={{ fontSize: '15px', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '7px' }}>
                <Bell size={15} color="var(--primary)" />
                <span>Appearance & Notifications</span>
              </h2>
              <p style={{ fontSize: '12.5px', color: 'var(--text-subtle)', margin: '4px 0 14px' }}>
                Customize how Opsdesk looks and which ticket alerts you receive.
              </p>

              {profileFeedback && (
                <div
                  style={{
                    padding: '9px 12px',
                    borderRadius: 'var(--radius-md)',
                    marginBottom: '12px',
                    fontSize: '12.5px',
                    backgroundColor: profileFeedback.type === 'ok' ? 'var(--resolved-bg)' : 'var(--urgent-bg)',
                    color: profileFeedback.type === 'ok' ? 'var(--resolved-text)' : 'var(--urgent-text)',
                  }}
                >
                  {profileFeedback.text}
                </div>
              )}

              <div
                style={{
                  padding: '12px',
                  borderRadius: 'var(--radius-md)',
                  backgroundColor: 'var(--bg-card-subtle)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  marginBottom: '12px',
                }}
              >
                <div>
                  <div style={{ fontSize: '13px', fontWeight: 600 }}>Interface Theme</div>
                  <div style={{ fontSize: '12px', color: 'var(--text-subtle)' }}>
                    Currently using {theme === 'dark' ? 'Espresso Dark' : 'Warm Beige'}
                  </div>
                </div>
                <button type="button" className="btn-secondary" onClick={toggleTheme}>
                  {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />}
                  <span>Switch</span>
                </button>
              </div>

              <label
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '10px',
                  padding: '10px 0',
                  borderBottom: '1px solid var(--border-subtle)',
                  cursor: 'pointer',
                  fontSize: '13px',
                }}
              >
                <input
                  type="checkbox"
                  checked={notifyOnAssign}
                  onChange={(e) => setNotifyOnAssign(e.target.checked)}
                />
                <span>Notify me when a ticket is assigned to me</span>
              </label>

              <label
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '10px',
                  padding: '10px 0',
                  cursor: 'pointer',
                  fontSize: '13px',
                }}
              >
                <input
                  type="checkbox"
                  checked={notifyOnStatusChange}
                  onChange={(e) => setNotifyOnStatusChange(e.target.checked)}
                />
                <span>Notify me on ticket status updates</span>
              </label>
            </div>

            <div style={{ marginTop: '16px', display: 'flex', justifyContent: 'flex-end' }}>
              <button
                type="button"
                className="btn-primary"
                onClick={handleSavePreferences}
                disabled={savingProfile}
              >
                {savingProfile ? 'Saving...' : 'Save Preferences'}
              </button>
            </div>
          </div>
        </div>
      )}

      {tab === 'access' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
              gap: '16px',
            }}
          >
            {/* Role & Hierarchy */}
            <div className="ops-card profile-anim">
              <h2 style={{ fontSize: '15px', fontWeight: 700, marginBottom: '10px' }}>Role & Reporting Hierarchy</h2>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '13px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-subtle)' }}>Assigned Role</span>
                  <strong>{user.role.name}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-subtle)' }}>Portal Archetype</span>
                  <span style={{ textTransform: 'capitalize' }}>{user.role.dashboard_archetype.replace('_', ' ')}</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-subtle)' }}>Hierarchy Rank</span>
                  <span className="font-mono">{user.role.hierarchy_rank}</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-subtle)' }}>Reports To</span>
                  <span>{user.reports_to_name || 'Top-level / Unassigned'}</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-subtle)' }}>Backup Assignee</span>
                  <span>{user.backup_assignee_name || 'None'}</span>
                </div>
              </div>
            </div>

            {/* Teams */}
            <div className="ops-card profile-anim">
              <h2 style={{ fontSize: '15px', fontWeight: 700, marginBottom: '10px', display: 'flex', alignItems: 'center', gap: '7px' }}>
                <Users size={15} color="var(--primary)" />
                <span>My Teams ({user.teams.length})</span>
              </h2>
              {user.teams.length === 0 ? (
                <div style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>
                  You are not a member of any team yet.
                </div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  {user.teams.map((t) => (
                    <div
                      key={t.id}
                      style={{
                        padding: '8px 10px',
                        borderRadius: 'var(--radius-md)',
                        backgroundColor: 'var(--bg-card-subtle)',
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        fontSize: '13px',
                      }}
                    >
                      <strong>{t.name}</strong>
                      <span className="badge badge-normal" style={{ textTransform: 'capitalize' }}>
                        {t.team_type.replace('_', ' ')} · {t.team_role}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Assigned Projects */}
          <div className="ops-card profile-anim">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
              <h2 style={{ fontSize: '15px', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '7px' }}>
                <FolderKanban size={15} color="var(--primary)" />
                <span>Accessible Projects ({projects.length})</span>
              </h2>
              <button type="button" className="btn-secondary" onClick={() => navigate('/feedback')}>
                View Tickets →
              </button>
            </div>
            {projects.length === 0 ? (
              <div style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>No projects currently assigned.</div>
            ) : (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: '10px' }}>
                {projects.map((p) => (
                  <div
                    key={p.id}
                    style={{
                      padding: '10px 12px',
                      borderRadius: 'var(--radius-md)',
                      border: '1px solid var(--border-subtle)',
                      backgroundColor: 'var(--bg-card-subtle)',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span className="font-mono" style={{ fontSize: '11px', fontWeight: 700, color: 'var(--primary)' }}>
                        {p.code}
                      </span>
                      <span className={`badge ${p.space_type === 'internal' ? 'badge-medium' : 'badge-progress'}`}>
                        {p.space_type.toUpperCase()}
                      </span>
                    </div>
                    <div style={{ fontWeight: 700, fontSize: '13.5px', marginTop: '4px' }}>{p.name}</div>
                    <div style={{ fontSize: '11.5px', color: 'var(--text-subtle)', marginTop: '3px' }}>
                      {p.stats.open} open · {p.stats.closed} closed
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Permissions */}
          <div className="ops-card profile-anim">
            <h2 style={{ fontSize: '15px', fontWeight: 700, marginBottom: '8px' }}>
              Effective Permissions ({user.permissions.length})
            </h2>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
              {user.permissions.map((perm) => (
                <span
                  key={perm}
                  className="font-mono"
                  style={{
                    fontSize: '11px',
                    padding: '3px 8px',
                    borderRadius: '4px',
                    backgroundColor: 'var(--bg-card-subtle)',
                    border: '1px solid var(--border-subtle)',
                    color: 'var(--text-muted)',
                  }}
                >
                  {perm}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export const ProfilePage: React.FC = () => {
  const { user } = useAuth();
  if (!user) return null;
  return <ProfileInner key={user.id} user={user} />;
};
