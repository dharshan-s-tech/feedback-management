import React, { useEffect, useRef, useState } from 'react';
import { Download } from 'lucide-react';
import { downloadFile, SpaceType, StatusTone } from '../lib/api';
import { useOptions } from '../lib/options';

export const FormError: React.FC<{ message?: string | null }> = ({ message }) => {
  const box = useRef<HTMLDivElement>(null);
  // In a long form the button is far below the message, on a phone out of sight
  useEffect(() => {
    if (message && box.current?.closest('[role="dialog"]')) box.current.scrollIntoView({ block: 'nearest' });
  }, [message]);
  return message ? (
    <div ref={box} role="alert" style={{ padding: '10px 12px', borderRadius: '6px', backgroundColor: 'var(--urgent-bg)', color: 'var(--urgent-text)', fontSize: '12.5px' }}>
      {message}
    </div>
  ) : null;
};

/** Clients are not told about spaces, so for them there is nothing to show. */
export const SpaceBadge: React.FC<{ space: SpaceType | null }> = ({ space }) => {
  const { labelOf } = useOptions();
  return space && <span className={`badge ${space === 'external' ? 'badge-progress' : 'badge-normal'}`}>{labelOf('space_types', space)}</span>;
};

const TONE_BADGES: Record<StatusTone, string> = {
  info: 'badge-progress',
  neutral: 'badge-normal',
  warning: 'badge-high',
  danger: 'badge-critical',
  success: 'badge-resolved',
};

/** A ticket status in the colour chosen for it in the settings. */
export const StatusBadge: React.FC<{ status: { name: string; tone: StatusTone } }> = ({ status }) => (
  <span className={`badge ${TONE_BADGES[status.tone]}`}>{status.name}</span>
);

/** Card shown when there is nothing yet: what it means, and what to do. */
export const EmptyState: React.FC<{ icon: React.ComponentType<{ size?: number; color?: string }>; title: string; text: string; children?: React.ReactNode }> = ({
  icon: Icon,
  title,
  text,
  children,
}) => (
  <div className="ops-card" style={{ textAlign: 'center', padding: '32px 24px', marginBottom: '24px' }}>
    <Icon size={26} color="var(--primary)" />
    <div style={{ fontSize: '15px', fontWeight: 700, margin: '8px 0 4px' }}>{title}</div>
    <p style={{ fontSize: '13px', color: 'var(--text-subtle)' }}>{text}</p>
    {children && <div style={{ marginTop: '14px', display: 'flex', justifyContent: 'center' }}>{children}</div>}
  </div>
);

/** The short number of a project; clients do not get one. */
export const FlagBadge: React.FC<{ flag: number | null }> = ({ flag }) =>
  flag !== null && <span className="badge badge-normal font-mono" style={{ fontSize: '10.5px', whiteSpace: 'nowrap' }}>Flag {flag}</span>;

interface QueryState {
  isLoading: boolean;
  error: Error | null;
}

/** Table row shown while a list is loading, failed to load, or is empty. */
export const TableNote: React.FC<{ colSpan: number; query: QueryState; isEmpty: boolean; empty: React.ReactNode }> = ({ colSpan, query, isEmpty, empty }) =>
  isEmpty ? (
    <tr>
      <td
        colSpan={colSpan}
        role={query.error ? 'alert' : undefined}
        style={{ textAlign: 'center', padding: '24px', color: query.error ? 'var(--urgent-text)' : 'var(--text-subtle)' }}
      >
        {query.isLoading ? 'Loading...' : query.error ? query.error.message : empty}
      </td>
    </tr>
  ) : null;

/** Card shown instead of a page section while it is loading or when it failed to load. */
export const QueryCard: React.FC<{ query: QueryState }> = ({ query }) => (
  <div className="ops-card" style={{ marginBottom: '24px', fontSize: '13px', color: 'var(--text-subtle)' }}>
    {query.error ? <FormError message={query.error.message} /> : 'Loading...'}
  </div>
);

/** Downloads through the API client, so an expired session is renewed first. */
export const DownloadButton: React.FC<{ path: string; fileName: string; label: string }> = ({ path, fileName, label }) => {
  const [busy, setBusy] = useState(false);
  // A failure is left unhandled on purpose: App shows it as a notification
  const handleClick = async () => {
    setBusy(true);
    try {
      await downloadFile(path, fileName);
    } finally {
      setBusy(false);
    }
  };
  return (
    <button type="button" onClick={handleClick} disabled={busy} className="btn-secondary">
      <Download size={14} />
      <span>{busy ? 'Preparing...' : label}</span>
    </button>
  );
};
