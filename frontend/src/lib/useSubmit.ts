import { useRef, useState } from 'react';

/** Runs one write at a time and keeps its loading and error state for the form. */
export function useSubmit() {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const busy = useRef(false);

  const submit = async (action: () => Promise<unknown>) => {
    if (busy.current) return;
    busy.current = true;
    setError('');
    setSubmitting(true);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong. Please try again.');
    } finally {
      busy.current = false;
      setSubmitting(false);
    }
  };

  return { submit, submitting, error, setError };
}
