import React, { useState } from 'react';
import { Download } from 'lucide-react';
import { downloadFile, SpaceType } from '../lib/api';

export const FormError: React.FC<{ message?: string | null }> = ({ message }) =>
  message ? (
    <div role="alert" style={{ padding: '10px 12px', borderRadius: '6px', backgroundColor: 'var(--urgent-bg)', color: 'var(--urgent-text)', fontSize: '12.5px' }}>
      {message}
    </div>
  ) : null;

/** Clients are not told about spaces, so for them there is nothing to show. */
export const SpaceBadge: React.FC<{ space: SpaceType | null }> = ({ space }) =>
  space && <span className={`badge ${space === 'external' ? 'badge-progress' : 'badge-medium'}`}>{space.toUpperCase()}</span>;

/** The short number of a project; clients do not get one. */
export const FlagBadge: React.FC<{ flag: number | null }> = ({ flag }) =>
  flag !== null && <span className="badge badge-medium font-mono" style={{ fontSize: '10.5px', whiteSpace: 'nowrap' }}>Flag {flag}</span>;

interface QueryState {
  isLoading: boolean;
  error: Error | null;
}

/** Table row shown while a list is loading, failed to load, or is empty. */
export const TableNote: React.FC<{ colSpan: number; query: QueryState; isEmpty: boolean; empty: string }> = ({ colSpan, query, isEmpty, empty }) =>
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
