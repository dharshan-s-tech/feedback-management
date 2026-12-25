import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check } from 'lucide-react';

interface Props {
  /** What the button does, read by screen readers. */
  label: string;
  trigger: React.ReactNode;
  className?: string;
  style?: React.CSSProperties;
  align?: 'left' | 'right';
  children: (close: () => void) => React.ReactNode;
}

/** A button with a small panel below it. The panel lies above everything, so a scrolling table cannot cut it off. */
export const Popover: React.FC<Props> = ({ label, trigger, className = 'btn-secondary', style, align = 'left', children }) => {
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [parent, setParent] = useState<Element>(document.body); // inside a dialog, or it would lie behind it

  useLayoutEffect(() => {
    if (!open || !button.current || !panel.current) return;
    const place = () => {
      if (!button.current || !panel.current) return;
      const at = button.current.getBoundingClientRect();
      const box = panel.current.getBoundingClientRect();
      const left = align === 'right' ? at.right - box.width : at.left;
      const below = at.bottom + 6;
      const lowest = window.innerHeight - box.height - 8;
      const above = at.top - box.height - 6;
      const top = below <= lowest ? below : above >= 8 ? above : Math.max(8, lowest);
      panel.current.style.left = `${Math.max(8, Math.min(left, window.innerWidth - box.width - 8))}px`;
      panel.current.style.top = `${top}px`;
    };
    place();
    panel.current.focus({ preventScroll: true });
    // Its content can grow, and the keyboard of a phone makes the window smaller
    const resized = new ResizeObserver(place);
    resized.observe(panel.current);
    window.addEventListener('resize', place);
    return () => { resized.disconnect(); window.removeEventListener('resize', place); };
  }, [open, align]);

  useEffect(() => {
    if (!open) return;
    const inside = (e: Event) => e.target instanceof Node && Boolean(panel.current?.contains(e.target));
    const onPress = (e: Event) => {
      if (!inside(e) && !button.current?.contains(e.target as Node)) setOpen(false);
    };
    const onScroll = (e: Event) => { if (!inside(e)) setOpen(false); };
    // Before the dialog underneath sees the key: it would close itself, or take the focus back
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        setOpen(false);
        button.current?.focus();
      } else if (e.key === 'Tab' && panel.current) {
        const items = [...panel.current.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled), summary')];
        const next = items.indexOf(document.activeElement as HTMLElement) + (e.shiftKey ? -1 : 1);
        e.preventDefault();
        e.stopPropagation();
        items.at(next % items.length)?.focus();
      }
    };
    document.addEventListener('pointerdown', onPress, true);
    document.addEventListener('scroll', onScroll, true);
    document.addEventListener('keydown', onKeyDown, true);
    return () => {
      document.removeEventListener('pointerdown', onPress, true);
      document.removeEventListener('scroll', onScroll, true);
      document.removeEventListener('keydown', onKeyDown, true);
    };
  }, [open]);

  const close = () => {
    setOpen(false);
    button.current?.focus();
  };

  return (
    <>
      <button
        ref={button}
        type="button"
        aria-label={label}
        title={label}
        aria-haspopup="true"
        aria-expanded={open}
        className={className}
        style={style}
        onClick={(e) => { e.stopPropagation(); setParent(e.currentTarget.closest('.modal-overlay') ?? document.body); setOpen((o) => !o); }}
      >
        {trigger}
      </button>
      {open && createPortal(
        // Clicks also reach the parents in React, e.g. the table row, which would open the ticket
        <div ref={panel} role="group" aria-label={label} tabIndex={-1} className="ops-card popover" onClick={(e) => e.stopPropagation()} onMouseDown={(e) => e.stopPropagation()}>
          {children(close)}
        </div>,
        parent
      )}
    </>
  );
};

/** One line of a menu. `active` shows the current choice. */
export const MenuItem: React.FC<{ active?: boolean; danger?: boolean; disabled?: boolean; onClick: () => void; children: React.ReactNode }> = ({ active, danger, disabled, onClick, children }) => (
  <button type="button" className={`menu-item${danger ? ' danger' : ''}`} aria-pressed={active} disabled={disabled} onClick={onClick}>
    <span>{children}</span>
    {active && <Check size={13} />}
  </button>
);
