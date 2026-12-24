import { useState } from 'react';

const PAGE_SIZE = 20;

/** Search and paging for lists that the server sends completely. */
export function usePagedList<T>(rows: T[], textOf: (row: T) => string) {
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);

  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = words.length ? rows.filter((r) => words.every((w) => textOf(r).toLowerCase().includes(w))) : rows;
  const pages = Math.max(1, Math.ceil(matches.length / PAGE_SIZE));
  const current = Math.min(page, pages); // the list may have become shorter

  return {
    visible: matches.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE),
    search,
    setSearch: (value: string) => {
      setSearch(value);
      setPage(1);
    },
    page: current,
    pages,
    setPage,
    total: matches.length,
  };
}
