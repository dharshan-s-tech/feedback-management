import React, { useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { CircleUser, LogOut } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { AVAILABILITY_COLORS } from '../lib/access';
import { useOptions } from '../lib/options';
import { useSubmit } from '../lib/useSubmit';
import { FormError } from './Feedback';
import { MenuItem } from './Popover';
import { Tabs } from './Tabs';

/** Name and role in the top bar. A click opens the profile, the mouse or the keyboard on it shows a small menu. */
export const ProfileMenu: React.FC<{ onLogout: () => void }> = ({ onLogout }) => {
  const { user, updateProfile } = useAuth();
  const { choices, labelOf } = useOptions();
  const { submit, submitting, error, setError } = useSubmit();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  if (!user) return null;

  const isClient = user.role.dashboard_archetype === 'client';
  const close = () => {
    setOpen(false);
    setError('');
  };

  return (
    <div
      style={{ position: 'relative' }}
      // Not for touch: there a tap goes straight to the profile
      onPointerEnter={(e) => { if (e.pointerType === 'mouse') setOpen(true); }}
      onPointerLeave={(e) => { if (e.pointerType === 'mouse') close(); }}
      onFocus={(e) => { if (e.target.matches(':focus-visible')) setOpen(true); }}
      onBlur={(e) => { if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) close(); }}
      onKeyDown={(e) => { if (e.key === 'Escape') close(); }}
    >
      <NavLink to="/profile" className="topbar-profile" aria-label="Profile" aria-expanded={open} onClick={close}>
        <span className="topbar-avatar">
          {user.initials}
          {!isClient && <span className="topbar-availability" style={{ backgroundColor: AVAILABILITY_COLORS[user.availability] }} />}
        </span>
        <span className="topbar-person">
          <strong>{user.name}</strong>
          <span>{user.role.name}{isClient ? '' : ` · ${labelOf('availabilities', user.availability)}`}</span>
        </span>
      </NavLink>

      {open && (
        <div className="profile-menu">
          <div className="profile-menu-panel" role="group" aria-label="Profile menu">
            <div className="profile-menu-part" style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <strong style={{ fontSize: '14px', overflowWrap: 'anywhere' }}>{user.name}</strong>
              <span className="badge badge-normal">{user.role.name}</span>
            </div>
            <div className="profile-menu-part" aria-busy={submitting}>
              <div role="status" style={{ display: 'flex', alignItems: 'center', gap: '7px', marginBottom: '8px' }}>
                <span style={{ width: '8px', height: '8px', borderRadius: '50%', backgroundColor: AVAILABILITY_COLORS[user.availability] }} />
                {labelOf('availabilities', user.availability)}
              </div>
              <Tabs
                items={choices('availabilities').map((c) => ({ key: c.value, label: c.label }))}
                value={user.availability}
                onChange={(availability) => {
                  if (!submitting && availability !== user.availability) void submit(() => updateProfile({ availability }));
                }}
              />
              {error && <div style={{ marginTop: '8px' }}><FormError message={error} /></div>}
            </div>
            <div style={{ padding: '6px' }}>
              <MenuItem onClick={() => { close(); navigate('/profile'); }}><span className="cell-line"><CircleUser size={14} /> Open Profile</span></MenuItem>
              <MenuItem danger onClick={onLogout}><span className="cell-line"><LogOut size={14} /> Log Out</span></MenuItem>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
