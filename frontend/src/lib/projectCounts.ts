import { ProjectStats } from './api';
import { ticketsLink } from './access';

/** The ticket counts of a project. Each one links to the list of these tickets. */
export const projectCounts = (projectId: string, stats: ProjectStats) => [
  { label: 'Open', value: stats.open, to: ticketsLink(projectId, { is_closed: 'false' }), color: undefined },
  { label: 'Blocked', value: stats.blocked, to: ticketsLink(projectId, { is_closed: 'false', only_blocked: 'true' }), color: stats.blocked > 0 ? 'var(--urgent-text)' : undefined },
  { label: 'Review', value: stats.needs_translation, to: ticketsLink(projectId, { is_closed: 'false', needs_review: 'true' }), color: stats.needs_translation > 0 ? 'var(--high-text)' : undefined },
  { label: 'Closed', value: stats.closed, to: ticketsLink(projectId, { is_closed: 'true' }), color: 'var(--resolved-text)' },
];
