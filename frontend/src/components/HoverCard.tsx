import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

const DELAY_MS = 250; // moving the mouse across the list shall not flash a card for every row
const GAP = 6;

interface Props {
  title: string;
  text?: string | null;
  /** Further parts with a small heading. Empty ones are left out. */
  notes?: Array<{ label: string; text?: string | null }>;
  children: React.ReactNode;
}

/** Around a shortened text: resting the mouse on it shows a card with all of it. */
export const HoverCard: React.FC<Props> = ({ title, text, notes = [], children }) => {
  const anchor = useRef<HTMLSpanElement>(null);
  const card = useRef<HTMLDivElement>(null);
  const timer = useRef<number | undefined>(undefined);
  const [open, setOpen] = useState(false);

  const hide = () => {
    window.clearTimeout(timer.current);
    setOpen(false);
  };
  useEffect(() => () => window.clearTimeout(timer.current), []);

  useLayoutEffect(() => {
    if (!open || !anchor.current || !card.current) return;
    const at = anchor.current.getBoundingClientRect();
    const box = card.current.getBoundingClientRect();
    const below = at.bottom + GAP;
    const top = below + box.height + GAP <= window.innerHeight ? below : Math.max(GAP, at.top - box.height - GAP);
    card.current.style.left = `${Math.max(GAP, Math.min(at.left, window.innerWidth - box.width - GAP))}px`;
    card.current.style.top = `${top}px`;
    window.addEventListener('scroll', hide, true);
    return () => window.removeEventListener('scroll', hide, true);
  }, [open]);

  return (
    <span
      ref={anchor}
      className="hover-card-anchor"
      // Not for touch: there a tap is a click
      onPointerEnter={(e) => { if (e.pointerType === 'mouse' && !e.buttons) timer.current = window.setTimeout(() => setOpen(true), DELAY_MS); }}
      onPointerLeave={hide}
      onPointerDown={hide}
    >
      {children}
      {open && createPortal(
        <div ref={card} role="tooltip" className="hover-card">
          <strong>{title}</strong>
          {text && <div className="hover-card-text">{text}</div>}
          {notes.filter((n) => n.text).map((n) => (
            <div key={n.label} className="hover-card-note">
              <span>{n.label}</span>
              <div className="hover-card-text">{n.text}</div>
            </div>
          ))}
        </div>,
        document.body
      )}
    </span>
  );
};
