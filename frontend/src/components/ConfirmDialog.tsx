import React, { useCallback, useState } from 'react';
import { ConfirmContext, Question } from '../lib/confirm';
import { Field, Modal } from './Modal';

/** Shows the questions of useConfirm in the usual pop-up. */
export const ConfirmProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [pending, setPending] = useState<(Question & { answer: (result: string | false) => void }) | null>(null);
  const [typed, setTyped] = useState('');

  const confirm = useCallback(
    (question: Question) =>
      new Promise<string | false>((resolve) => {
        setTyped('');
        setPending({ ...question, answer: resolve });
      }),
    []
  );
  const answer = (yes: boolean) => {
    pending?.answer(yes && (typed.trim() || 'yes'));
    setPending(null);
  };
  const matches = pending?.typeToConfirm
    ? typed.trim().toUpperCase() === pending.typeToConfirm.toUpperCase()
    : !pending?.ask || typed.trim().length >= 3;

  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      {pending && (
        <Modal title={pending.title} onClose={() => answer(false)} maxWidth="440px">
          <form
            style={{ display: 'flex', flexDirection: 'column', gap: '14px', fontSize: '13px' }}
            onSubmit={(e) => {
              e.preventDefault();
              if (matches) answer(true);
            }}
          >
            <p>{pending.text}</p>
            {pending.typeToConfirm && (
              <Field label={`Type ${pending.typeToConfirm} to confirm`}>
                <input autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} />
              </Field>
            )}
            {pending.ask && (
              <Field label={pending.ask}>
                <textarea required rows={3} value={typed} onChange={(e) => setTyped(e.target.value)} />
              </Field>
            )}
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
              <button type="button" className="btn-secondary" onClick={() => answer(false)}>Cancel</button>
              <button type="submit" className={pending.ask ? 'btn-primary' : 'btn-danger'} disabled={!matches}>{pending.confirmLabel}</button>
            </div>
          </form>
        </Modal>
      )}
    </ConfirmContext.Provider>
  );
};
