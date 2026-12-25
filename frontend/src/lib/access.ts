import { Archetype } from './api';

// Permissions that open a page. The sidebar and the route guards both read this list.
export const PAGE_PERMISSIONS = {
  admin: ['project:create', 'taxonomy:manage'],
  people: ['user:manage', 'team:manage'],
  settings: ['status:manage', 'role:manage', 'email_route:manage', 'audit:view', 'email_log:view', 'ticket:publish_client_update'],
};

// Colours of the availability dot; the names come from the server
export const AVAILABILITY_COLORS: Record<string, string> = {
  available: 'var(--resolved-dot)',
  on_break: 'var(--high-dot)',
  on_leave: 'var(--urgent-dot)',
  offline: 'var(--low-dot)',
};

// The sidebar, the page headings and the breadcrumbs use the same names
export const PAGE_NAMES = {
  admin: 'Projects',
  support: 'Project Pulse',
  dev: 'Workspace',
  client: 'Dashboard',
  tickets: 'Tickets',
  feedback: 'My Feedback',
  people: 'People & Teams',
  settings: 'Settings',
};

/** The search field of the ticket list, for the keyboard shortcut. */
export const TICKET_SEARCH_ID = 'ticket-search';

export const CLIENT_TEXT_HINT = 'Shown to the client. Use plain language, no internal terms';

/** Names of the ticket fields; clients read everyday words. The Excel export uses the same ones. */
export const fieldNames = (isClient: boolean) =>
  isClient
    ? { module: 'Area', severity: 'Priority', severities: 'priorities', subject: 'Summary', noModule: 'General' }
    : { module: 'Module', severity: 'Severity', severities: 'severities', subject: 'Subject', noModule: '—' };

export const HOME_NAMES: Record<Archetype, string> = {
  admin: PAGE_NAMES.admin,
  business_support: PAGE_NAMES.support,
  developer: PAGE_NAMES.dev,
  client: PAGE_NAMES.client,
};

/** The ticket list with filters already set, for the numbers on project cards. */
export const ticketsLink = (projectId: string, filters: Record<string, string> = {}): string =>
  `/feedback?${new URLSearchParams({ project_id: projectId, ...filters })}`;

const HOME_ROUTES: Record<Archetype, string> = {
  admin: '/admin',
  business_support: '/support',
  developer: '/dev',
  client: '/client',
};

/** Where to go after sign-in: the page that was asked for, unless it is somebody's home page. */
export const landingRoute = (archetype: Archetype, requested?: string): string =>
  requested && !Object.values(HOME_ROUTES).includes(requested) ? requested : HOME_ROUTES[archetype];
