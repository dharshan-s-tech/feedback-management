import React, { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { NavLink, useMatch, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard,
  ListChecks,
  SlidersHorizontal,
  FolderKanban,
  LogOut,
  Menu,
  Plus,
  Layers,
  Users,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { AVAILABILITY_COLORS, PAGE_NAMES, PAGE_PERMISSIONS, TICKET_SEARCH_ID } from '../lib/access';
import { apiFetch, ProjectItem } from '../lib/api';
import { useOptions } from '../lib/options';
import { StaffUpdates } from './ClientUpdates';
import { useSidebarEntrance } from '../lib/motion';
import logoLight from '../assets/pravartak-logo-light.png';

interface AppShellProps {
  children: React.ReactNode;
  onRaiseTicket: () => void;
  onSelectTicket: (id: string) => void;
}

export const AppShell: React.FC<AppShellProps> = ({ children, onRaiseTicket, onSelectTicket }) => {
  const { user, logout, hasPermission, previewRole } = useAuth();
  const navigate = useNavigate();
  const { labelOf, version } = useOptions();
  const sidebarRef = useSidebarEntrance();
  const onProjectPage = Boolean(useMatch('/projects/:projectSlug')); // has its own button for new tickets
  const [menuOpen, setMenuOpen] = useState(false); // only matters on small screens
  const { data: projects } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<{ data: ProjectItem[] }>('/projects'),
  });
  const noProjects = projects?.data.length === 0;

  // "/" or Ctrl+K goes to the ticket search from anywhere, but not out of a pop-up or a text field
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && (e.target.isContentEditable || e.target.matches('input, select, textarea'));
      const pressed = (e.key === '/' && !typing) || (e.key.toLowerCase() === 'k' && (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey);
      if (!pressed || e.defaultPrevented || document.querySelector('[role="dialog"]')) return;
      e.preventDefault();
      const search = document.getElementById(TICKET_SEARCH_ID);
      if (search) search.focus();
      else navigate('/feedback', { state: { focusSearch: true } });
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [navigate]);

  if (!user) return null;

  const archetype = user.role.dashboard_archetype;
  const isClient = archetype === 'client';

  // Same rule as the route guards in App: staff only, by portal type or permission
  const canOpen = (permissions: string[]) =>
    archetype === 'admin' || (archetype !== 'client' && permissions.some(hasPermission));

  const navItems: Array<{ to: string; label: string; icon: React.ComponentType<any>; show: boolean }> = [
    {
      to: '/admin',
      label: PAGE_NAMES.admin,
      icon: FolderKanban,
      show: canOpen(PAGE_PERMISSIONS.admin),
    },
    {
      to: '/support',
      label: PAGE_NAMES.support,
      icon: LayoutDashboard,
      show: archetype === 'business_support' || archetype === 'admin',
    },
    {
      to: '/dev',
      label: PAGE_NAMES.dev,
      icon: Layers,
      show: archetype === 'developer',
    },
    {
      to: '/client',
      label: PAGE_NAMES.client,
      icon: Users,
      show: archetype === 'client',
    },
    {
      to: '/feedback',
      label: isClient ? PAGE_NAMES.feedback : PAGE_NAMES.tickets,
      icon: ListChecks,
      show: true,
    },
    {
      to: '/people',
      label: PAGE_NAMES.people,
      icon: Users,
      show: canOpen(PAGE_PERMISSIONS.people),
    },
    {
      to: '/settings',
      label: PAGE_NAMES.settings,
      icon: SlidersHorizontal,
      show: canOpen(PAGE_PERMISSIONS.settings),
    },
  ];

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <div className="app-container">
      {/* Sidebar */}
      {menuOpen && <div className="sidebar-backdrop" onClick={() => setMenuOpen(false)} />}
      <aside
        ref={sidebarRef}
        className={`sidebar${menuOpen ? ' open' : ''}`}
        onClick={(e) => {
          if ((e.target as HTMLElement).closest('a')) setMenuOpen(false);
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') setMenuOpen(false);
        }}
      >
        <div
          className="sb-anim"
          style={{
            padding: '18px 18px 14px',
            display: 'flex',
            flexDirection: 'column',
            gap: '12px',
            borderBottom: '1px solid var(--border-sidebar)',
          }}
        >
          <img src={logoLight} alt="IITM Pravartak" style={{ width: '100%', maxWidth: '188px', height: 'auto', display: 'block' }} />
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '16px', fontWeight: 700, letterSpacing: '-0.02em', color: 'var(--text-on-dark)' }}>Opsdesk</span>
          {version && !isClient && (
          <span
            style={{
              fontSize: '10.5px',
              fontFamily: 'JetBrains Mono, monospace',
              backgroundColor: 'rgba(255,255,255,0.08)',
              color: 'var(--text-on-dark-muted)',
              padding: '2px 6px',
              borderRadius: '4px',
            }}
          >
            v{version}
          </span>
          )}
          </div>
        </div>

        <nav style={{ flex: 1, padding: '14px 10px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <div
              style={{
                fontSize: '10px',
                textTransform: 'uppercase',
                letterSpacing: '0.08em',
                color: 'var(--text-on-dark-muted)',
                fontWeight: 600,
                padding: '6px 10px',
              }}
            >
            {user.role.name}
          </div>

          {navItems
            .filter((i) => i.show)
            .map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className="sb-anim"
                  style={({ isActive }) => ({
                    display: 'flex',
                    alignItems: 'center',
                    gap: '10px',
                    padding: '9px 12px',
                    borderRadius: '6px',
                    textDecoration: 'none',
                    fontSize: '13px',
                    fontWeight: isActive ? 600 : 500,
                    backgroundColor: isActive ? 'var(--bg-sidebar-active)' : 'transparent',
                    color: isActive ? 'var(--text-on-dark)' : 'var(--text-on-dark-muted)',
                    transition: 'background-color 0.15s ease, color 0.15s ease',
                  })}
                >
                  <Icon size={16} />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
        </nav>

        {/* User Footer */}
        <div
          style={{
            padding: '12px',
            borderTop: '1px solid var(--border-sidebar)',
            backgroundColor: 'rgba(0,0,0,0.2)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '6px',
          }}
        >
          <NavLink
            to="/profile"
            title="View & edit your profile"
            style={({ isActive }) => ({
              display: 'flex',
              alignItems: 'center',
              gap: '10px',
              minWidth: 0,
              flex: 1,
              padding: '5px 6px',
              borderRadius: '6px',
              textDecoration: 'none',
              backgroundColor: isActive ? 'var(--bg-sidebar-active)' : 'transparent',
              transition: 'background-color 0.15s ease',
            })}
          >
            <div
              style={{
                width: '34px',
                height: '34px',
                borderRadius: '50%',
                backgroundColor: 'var(--bg-sidebar-active)',
                color: 'var(--text-on-dark)',
                fontWeight: 700,
                fontSize: '12px',
                position: 'relative',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                flexShrink: 0,
              }}
            >
              {user.initials}
              {!isClient && (
                <span
                  style={{
                    position: 'absolute',
                    bottom: 0,
                    right: 0,
                    width: '9px',
                    height: '9px',
                    borderRadius: '50%',
                    border: '2px solid var(--bg-sidebar)',
                    backgroundColor: AVAILABILITY_COLORS[user.availability],
                  }}
                />
              )}
            </div>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: '12.5px', fontWeight: 600, color: 'var(--text-on-dark)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {user.name}
              </div>
              <div style={{ fontSize: '11px', color: 'var(--text-on-dark-muted)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {user.role.name}{isClient ? '' : ` · ${labelOf('availabilities', user.availability)}`}
              </div>
            </div>
          </NavLink>

          <button
            type="button"
            onClick={handleLogout}
            title="Sign out"
            aria-label="Sign out"
            style={{ background: 'transparent', border: 'none', color: 'var(--text-on-dark-muted)', cursor: 'pointer', padding: '5px', display: 'inline-flex', alignItems: 'center' }}
          >
            <LogOut size={15} />
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="main-wrapper">
        <header className="topbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <button type="button" className="btn-secondary menu-button" aria-label="Open menu" aria-expanded={menuOpen} onClick={() => setMenuOpen(true)}>
              <Menu size={16} />
            </button>
            <span className="badge badge-progress portal-name">{labelOf('archetypes', archetype)} Portal</span>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            {!isClient && <StaffUpdates onSelectTicket={onSelectTicket} />}
            {!onProjectPage && <button
              type="button"
              onClick={onRaiseTicket}
              disabled={noProjects}
              title={noProjects ? isClient ? 'No projects are assigned to your account yet. Please contact support.' : 'You are not assigned to any project yet' : undefined}
              className="btn-primary"
            >
              <Plus size={14} />
              <span>{isClient ? 'Send Feedback' : 'New Ticket'}</span>
            </button>}
          </div>
        </header>

        {previewRole && (
          <div role="status" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '12px', flexWrap: 'wrap', padding: '8px 16px', fontSize: '12.5px', backgroundColor: 'var(--high-bg)', color: 'var(--high-text)' }}>
            <span>You see the menus and pages of <strong>{previewRole}</strong>. The data and the fields of a ticket are those of your own account, and nothing can be changed.</span>
            {/* A full page load, so nothing of the preview stays behind */}
            <a href="/settings" className="btn-secondary" style={{ padding: '3px 9px', fontSize: '11.5px' }}>Stop preview</a>
          </div>
        )}
        <main style={{ flex: 1 }}>{children}</main>
      </div>
    </div>
  );
};
