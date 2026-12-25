import React, { useEffect, useRef } from 'react';
import { useModalEntrance } from './motion';

const FOCUSABLE = 'a[href], button, input, select, textarea, summary, [tabindex]:not([tabindex="-1"])';

// Open dialogs, topmost last: only that one reacts to the keyboard
const openDialogs: HTMLElement[] = [];

/**
 * Keyboard behaviour and entrance animation of a modal. Put the returned ref on an element with
 * role="dialog" and tabIndex={-1}. Escape closes it, Tab stays inside, and focus returns afterwards.
 */
export function useDialog(onClose: () => void) {
  const ref = useModalEntrance();
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const opener = document.activeElement;
    openDialogs.push(dialog);
    if (!dialog.contains(opener)) dialog.focus({ preventScroll: true });

    const onKeyDown = (e: KeyboardEvent) => {
      if (openDialogs.at(-1) !== dialog || e.defaultPrevented || e.isComposing) return;
      if (e.key === 'Escape') {
        e.preventDefault(); // so a dialog underneath does not close as well
        close.current();
      } else if (e.key === 'Tab') {
        const items = [...dialog.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
          (el) => !el.matches(':disabled') && el.getClientRects().length > 0
        );
        const active = document.activeElement;
        const outside = active === dialog || !dialog.contains(active);
        const edge = e.shiftKey ? items[0] : items.at(-1);
        if (outside || active === edge || items.length === 0) {
          e.preventDefault();
          (e.shiftKey ? items.at(-1) : items[0])?.focus();
        }
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      openDialogs.splice(openDialogs.indexOf(dialog), 1);
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true });
    };
  }, [ref]);

  return ref;
}

/** For the overlay: closes on a press outside the box, but not when a text selection ends there. */
export const closeOnBackdrop = (onClose: () => void) => (e: React.MouseEvent) => {
  if (e.target === e.currentTarget) onClose();
};
