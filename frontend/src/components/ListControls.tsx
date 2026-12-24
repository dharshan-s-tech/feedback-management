import React from 'react';

export const Pager: React.FC<{ page: number; pages: number; total: number; onPage: (page: number) => void }> = ({ page, pages, total, onPage }) => (
  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12px', color: 'var(--text-subtle)' }}>
    <span>{total} {total === 1 ? 'entry' : 'entries'}</span>
    {pages > 1 && (
      <>
        <button type="button" className="btn-secondary" disabled={page <= 1} onClick={() => onPage(page - 1)} style={{ padding: '4px 8px' }}>Prev</button>
        <span>{page}/{pages}</span>
        <button type="button" className="btn-secondary" disabled={page >= pages} onClick={() => onPage(page + 1)} style={{ padding: '4px 8px' }}>Next</button>
      </>
    )}
  </div>
);

interface PagedList {
  search: string;
  setSearch: (value: string) => void;
  page: number;
  pages: number;
  setPage: (page: number) => void;
  total: number;
}

/** Search box and pager for usePagedList. */
export const ListControls: React.FC<{ list: PagedList; placeholder: string; children?: React.ReactNode }> = ({ list, placeholder, children }) => (
  <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '12px', flexWrap: 'wrap' }}>
    <input
      type="search"
      aria-label={placeholder}
      placeholder={placeholder}
      value={list.search}
      onChange={(e) => list.setSearch(e.target.value)}
      style={{ flex: '1 1 200px', maxWidth: '340px', height: '34px', padding: '0 10px', fontSize: '12.5px' }}
    />
    <Pager page={list.page} pages={list.pages} total={list.total} onPage={list.setPage} />
    <div style={{ marginLeft: 'auto', display: 'flex', gap: '8px' }}>{children}</div>
  </div>
);
