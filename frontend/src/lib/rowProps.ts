import React from 'react';

/** A table row that opens something, with the mouse and with the Enter key. */
export const rowProps = (open: () => void) => ({
  className: 'clickable',
  tabIndex: 0,
  onClick: open,
  onKeyDown: (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && e.target === e.currentTarget) open();
  },
});
