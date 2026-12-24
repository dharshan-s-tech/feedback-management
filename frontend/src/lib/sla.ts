import { useEffect, useState } from 'react';

export interface TicketSla {
  enabled: boolean;
  minutes?: number;
  due_at?: string;
  breached_at?: string | null;
  is_breached: boolean;
  status: 'none' | 'active' | 'breached' | 'met' | 'closed_breached';
}

/** Minutes per severity; severities without a timer are missing. */
export type SlaTimers = Record<string, number>;

export const SLA_UNITS = [
  { key: 'days', label: 'Days', minutes: 1440 },
  { key: 'hours', label: 'Hours', minutes: 60 },
  { key: 'minutes', label: 'Mins', minutes: 1 },
] as const;
export type SlaUnit = (typeof SLA_UNITS)[number];

/** The largest unit that shows the duration as a whole number. */
export const bestUnit = (minutes: number | null | undefined): SlaUnit =>
  minutes ? SLA_UNITS.find((u) => minutes % u.minutes === 0)! : SLA_UNITS[1];

/** The current time, updated every second while `enabled`. */
export function useLiveNow(enabled: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!enabled) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [enabled]);
  return now;
}

export function formatSeconds(total: number): string {
  const [d, h, m, s] = [Math.floor(total / 86400), Math.floor((total % 86400) / 3600), Math.floor((total % 3600) / 60), total % 60];
  if (d) return `${d}d ${h}h ${m}m`;
  if (h) return `${h}h ${m}m`;
  return m ? `${m}m ${s}s` : `${s}s`;
}

export function formatMinutes(minutes: number | null | undefined): string {
  if (!minutes) return 'Not set';
  const parts = [[Math.floor(minutes / 1440), 'd'], [Math.floor((minutes % 1440) / 60), 'h'], [minutes % 60, 'm']] as const;
  return parts.filter(([n]) => n > 0).map(([n, unit]) => `${n}${unit}`).join(' ');
}
