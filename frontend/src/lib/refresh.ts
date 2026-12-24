import { QueryClient } from '@tanstack/react-query';

/** Everything on screen that is computed from tickets. Call after any ticket change. */
export const refreshTicketData = (queryClient: QueryClient) =>
  Promise.all(
    ['tickets', 'ticket-detail', 'projects', 'project-detail', 'bs-hub', 'survey-charts', 'sla-alerts', 'meeting-notes', 'rbac-users', 'rbac-teams'].map((key) =>
      queryClient.invalidateQueries({ queryKey: [key] })
    )
  );
