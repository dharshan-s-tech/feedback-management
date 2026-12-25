import { useQuery } from '@tanstack/react-query';
import { apiFetch } from './api';

export interface Choice {
  value: string;
  label: string;
}

type OptionKey =
  | 'archetypes'
  | 'seniorities'
  | 'availabilities'
  | 'team_types'
  | 'project_statuses'
  | 'ticket_sources'
  | 'space_types'
  | 'severities'
  | 'taxonomy_visibilities'
  | 'comment_visibilities'
  | 'scan_verdicts'
  | 'status_tones'
  | 'shift_suggestions'
  | 'upload_types';

// One colour per project status on every page; a status without an entry looks neutral
const PROJECT_STATUS_BADGES: Record<string, string> = {
  active: 'badge-resolved',
  at_risk: 'badge-critical',
  on_hold: 'badge-high',
  completed: 'badge-resolved',
};
export const projectStatusBadge = (status: string) => `badge ${PROJECT_STATUS_BADGES[status] ?? 'badge-normal'}`;

// Fixed choices come from the server, which also validates them.
export const useOptions = () => {
  const { data } = useQuery({
    queryKey: ['options'],
    queryFn: () => apiFetch<Record<OptionKey, Choice[]> & { version: string; sla_max_minutes: number }>('/rbac/options'),
    staleTime: Infinity,
  });
  const choices = (key: OptionKey): Choice[] => data?.[key] ?? [];
  const labelOf = (key: OptionKey, value: string) =>
    choices(key).find((c) => c.value === value)?.label ?? value.replaceAll('_', ' ');
  return { choices, labelOf, version: data?.version, slaMaxMinutes: data?.sla_max_minutes };
};
