import React, { useState } from 'react';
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
import { AVAILABILITY_COLORS, PAGE_PERMISSIONS } from '../lib/access';
import { apiFetch, ProjectItem } from '../lib/api';
import { useOptions } from '../lib/options';
import { useSidebarEntrance } from '../lib/motion';
import logoLight from '../assets/pravartak-logo-light.png';

interface AppShellProps {
  children: React.ReactNode;
  onRaiseTicket: () => void;
}

export const AppShell: React.FC<AppShellProps> = ({ children, onRaiseTicket }) => {
  const { user, logout, hasPermission } = useAuth();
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

  if (!user) return null;

  const archetype = user.role.dashboard_archetype;
  const isClient = archetype === 'client';

  // Same rule as the route guards in App: staff only, by portal type or permission
  const canOpen = (permissions: string[]) =>
    archetype === 'admin' || (archetype !== 'client' && permissions.some(hasPermission));

  const navItems: Array<{ to: string; label: string; icon: React.ComponentType<any>; show: boolean }> = [
    {
      to: '/admin',
      label: 'Projects',
      icon: FolderKanban,
      show: canOpen(PAGE_PERMISSIONS.admin),
    },
    {
      to: '/support',
      label: 'Project Pulse',
      icon: LayoutDashboard,
      show: archetype === 'business_support' || archetype === 'admin',
    },
    {
      to: '/dev',
      label: 'Workspace',
      icon: Layers,
      show: archetype === 'developer',
    },
    {
      to: '/client',
      label: 'Dashboard',
      icon: Users,
      show: archetype === 'client',
    },
    {
      to: '/feedback',
      label: isClient ? 'My Feedback' : 'Tickets',
      icon: ListChecks,
      show: true,
    },
    {
      to: '/people',
      label: 'People & Teams',
      icon: Users,
      show: canOpen(PAGE_PERMISSIONS.people),
    },
    {
      to: '/settings',
      label: 'Settings',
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
            <span className="badge badge-progress">{labelOf('archetypes', archetype)} Portal</span>
          </div>

          {!onProjectPage && <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <button
              type="button"
              onClick={onRaiseTicket}
              disabled={noProjects}
              title={noProjects ? 'You are not assigned to any project yet' : undefined}
              className="btn-primary"
            >
              <Plus size={14} />
              <span>{isClient ? 'Submit Feedback' : 'Raise Ticket'}</span>
            </button>
          </div>}
        </header>

        <main style={{ flex: 1 }}>{children}</main>
      </div>
    </div>
  );
};
