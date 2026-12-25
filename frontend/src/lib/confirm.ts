import { createContext, useContext } from 'react';

export interface Question {
  title: string;
  text: string;
  confirmLabel: string;
  /** Has to be typed before the button works, for things that cannot be undone. */
  typeToConfirm?: string;
  /** Label of a text field that has to be filled in; the answer is then the text. */
  ask?: string;
}

export const ConfirmContext = createContext<(question: Question) => Promise<string | false>>(async () => false);

/** Asks before something is deleted or reset: `if (!(await confirm({ ... }))) return;` */
export const useConfirm = () => useContext(ConfirmContext);

/** Wraps the closing of a form: asks first when something was typed that is not saved yet. */
export const useGuardedClose = (onClose: () => void) => {
  const confirm = useConfirm();
  return async (unsaved: boolean) => {
    const question = { title: 'Close without saving?', text: 'What you entered here will be lost.', confirmLabel: 'Close without saving' };
    if (!unsaved || (await confirm(question))) onClose();
  };
};
