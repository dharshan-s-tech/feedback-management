import { Archetype } from './api';

// Permissions that open a page. The sidebar and the route guards both read this list.
export const PAGE_PERMISSIONS = {
  admin: ['project:create', 'taxonomy:manage'],
  people: ['user:manage', 'team:manage'],
  settings: ['status:manage', 'role:manage', 'email_route:manage', 'audit:view', 'email_log:view'],
};

// Colours of the availability dot; the names come from the server
export const AVAILABILITY_COLORS: Record<string, string> = {
  available: 'var(--resolved-dot)',
  on_break: 'var(--high-dot)',
  on_leave: 'var(--urgent-dot)',
  offline: 'var(--low-dot)',
};

const HOME_ROUTES: Record<Archetype, string> = {
  admin: '/admin',
  business_support: '/support',
  developer: '/dev',
  client: '/client',
};

/** Where to go after sign-in: the page that was asked for, unless it is somebody's home page. */
export const landingRoute = (archetype: Archetype, requested?: string): string =>
  requested && !Object.values(HOME_ROUTES).includes(requested) ? requested : HOME_ROUTES[archetype];
