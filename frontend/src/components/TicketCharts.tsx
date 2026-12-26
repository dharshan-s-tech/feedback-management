import React from 'react';
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import { StatusTone } from '../lib/api';
import { useOptions } from '../lib/options';

interface Row {
  name: string;
  count: number;
}

export interface TicketChartData {
  total: number;
  by_module: Row[];
  by_severity: Row[];
  by_status: Array<Row & { tone: StatusTone }>;
}

const SEVERITY_COLORS: Record<string, string> = { critical: 'var(--urgent-dot)', high: 'var(--high-dot)', medium: 'var(--medium-dot)', low: 'var(--low-dot)' };

const TONE_COLORS: Record<StatusTone, string> = {
  info: 'var(--primary)',
  neutral: 'var(--normal-dot)',
  warning: 'var(--high-dot)',
  danger: 'var(--urgent-dot)',
  success: 'var(--resolved-dot)',
};

const TOOLTIP_COLORS = {
  contentStyle: { backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-subtle)' },
  itemStyle: { color: 'var(--text-main)' },
};

const share = (rows: Row[], count: number) => count / Math.max(1, ...rows.map((r) => r.count));
const hint = (name: string, count: number) => `${name}: ${count}. Show these tickets`;

/** The tickets of the current filters as diagrams. Every part opens the list of its tickets. */
export const TicketCharts: React.FC<{
  data: TicketChartData;
  names: { module: string; severity: string };
  onPick: (filter: { module_name: string } | { severity: string } | { status_name: string }) => void;
}> = ({ data, names, onPick }) => {
  const { labelOf } = useOptions();
  const severities = data.by_severity.filter((r) => r.count > 0).map((r) => ({ ...r, label: labelOf('severities', r.name), color: SEVERITY_COLORS[r.name] ?? 'var(--normal-dot)' }));

  return (
    <div className="ticket-charts">
      <section className="ops-card" aria-label={`By ${names.module}`}>
        <h2>By {names.module}</h2>
        <div className="chart-columns">
          {data.by_module.map((r) => (
            <button key={r.name} type="button" title={hint(r.name, r.count)} onClick={() => onPick({ module_name: r.name })}>
              <span className="chart-column">
                <strong>{r.count}</strong>
                <span className="chart-bar" style={{ height: `calc((100% - 24px) * ${share(data.by_module, r.count)})` }} />
              </span>
              <span className="chart-name">{r.name}</span>
            </button>
          ))}
        </div>
      </section>

      <section className="ops-card" aria-label={`By ${names.severity}`}>
        <h2>By {names.severity}</h2>
        <div className="chart-donut">
          <ResponsiveContainer>
            <PieChart>
              <Pie isAnimationActive={false} data={severities} dataKey="count" nameKey="label" innerRadius={52} outerRadius={76} paddingAngle={severities.length > 1 ? 2 : 0} stroke="none" style={{ cursor: 'pointer', outline: 'none' }} onClick={(_, index) => onPick({ severity: severities[index].name })}>
                {severities.map((r) => <Cell key={r.name} fill={r.color} />)}
              </Pie>
              <Tooltip {...TOOLTIP_COLORS} />
            </PieChart>
          </ResponsiveContainer>
          <div className="chart-total"><strong>{data.total}</strong>{data.total === 1 ? 'ticket' : 'tickets'}</div>
        </div>
        <div className="chart-legend">
          {severities.map((r) => (
            <button key={r.name} type="button" title={hint(r.label, r.count)} onClick={() => onPick({ severity: r.name })}>
              <span className="badge-dot" style={{ backgroundColor: r.color }} /> {r.label}: <strong>{r.count}</strong>
            </button>
          ))}
        </div>
      </section>

      <section className="ops-card" aria-label="By Status">
        <h2>By Status</h2>
        <div className="chart-rows">
          {data.by_status.map((r) => (
            <button key={r.name} type="button" title={hint(r.name, r.count)} onClick={() => onPick({ status_name: r.name })}>
              <span className="chart-name">{r.name}</span>
              <span className="chart-row">
                <span className="chart-bar" style={{ width: `${100 * share(data.by_status, r.count)}%`, backgroundColor: TONE_COLORS[r.tone] }} />
                <strong>{r.count}</strong>
              </span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
};
