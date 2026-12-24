import React, { useId } from 'react';
import { X } from 'lucide-react';
import { useDialog } from '../lib/useDialog';
import { FormError } from './Feedback';

export const Modal: React.FC<{ title: string; onClose: () => void; maxWidth?: string; children: React.ReactNode }> = ({
  title,
  onClose,
  maxWidth = '520px',
  children,
}) => {
  const modalRef = useDialog(onClose);
  const titleId = useId();
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div
        ref={modalRef}
        role="dialog"
        tabIndex={-1}
        aria-modal="true"
        aria-labelledby={titleId}
        className="modal-content"
        onClick={(e) => e.stopPropagation()}
        style={{ maxWidth, padding: '24px', overflowY: 'auto' }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
          <h2 id={titleId} style={{ fontSize: '18px', fontWeight: 700 }}>{title}</h2>
          <button aria-label="Close" type="button" onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
};

/** A create or edit form in a modal, with its error and buttons. */
export const FormModal: React.FC<{
  title: string;
  onClose: () => void;
  onSubmit: () => void;
  submitting: boolean;
  error: string;
  submitLabel: string;
  readOnly?: boolean;
  maxWidth?: string;
  children: React.ReactNode;
}> = ({ title, onClose, onSubmit, submitting, error, submitLabel, readOnly, maxWidth, children }) => (
  <Modal title={title} onClose={onClose} maxWidth={maxWidth}>
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <fieldset disabled={readOnly} style={{ border: 'none', padding: 0, margin: 0, minWidth: 0, display: 'flex', flexDirection: 'column', gap: '12px', fontSize: '13px' }}>
        {children}
      </fieldset>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', marginTop: '14px' }}>
        <FormError message={error} />
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
          <button type="button" onClick={onClose} className="btn-secondary">{readOnly ? 'Close' : 'Cancel'}</button>
          {!readOnly && (
            <button type="submit" disabled={submitting} className="btn-primary">{submitting ? 'Saving...' : submitLabel}</button>
          )}
        </div>
      </div>
    </form>
  </Modal>
);

/** Label around its control, so clicking the label focuses it and screen readers announce it. */
export const Field: React.FC<{ label: string; hint?: string; children: React.ReactNode }> = ({ label, hint, children }) => (
  <label className="ops-field">
    <span>{label}</span>
    {children}
    {hint && <small>{hint}</small>}
  </label>
);

export const CheckField: React.FC<{ label: string; checked: boolean; onChange: (checked: boolean) => void; disabled?: boolean }> = ({
  label,
  checked,
  onChange,
  disabled,
}) => (
  <label style={{ display: 'flex', alignItems: 'center', gap: '7px', fontSize: '12.5px' }}>
    <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
    <span>{label}</span>
  </label>
);
