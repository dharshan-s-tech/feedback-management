import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { apiFetch } from '../lib/api';
import { FormError } from '../components/Feedback';
import { useSubmit } from '../lib/useSubmit';
import { useAuth } from '../context/AuthContext';

export const VerifyEmailPage: React.FC = () => {
  const { refreshUser } = useAuth();
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('token') || '');
  const [message, setMessage] = useState('');
  const { submit, submitting, error } = useSubmit();

  // Needs a click, so that mail scanners which open links do not confirm the address
  const handleConfirm = () =>
    submit(async () => {
      const res = await apiFetch<{ pending_approval: boolean }>('/auth/verify-email', {
        method: 'POST',
        body: JSON.stringify({ token }),
      });
      window.history.replaceState(null, '', window.location.pathname);
      setMessage(
        res.pending_approval
          ? 'Email confirmed. An administrator must approve your account before you can sign in.'
          : 'Email confirmed. Please sign in with this address.'
      );
      await refreshUser();
    });

  return (
    <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '24px' }}>
      <div className="ops-card" style={{ width: '100%', maxWidth: '420px', padding: '32px' }}>
        <h1 style={{ fontSize: '20px', fontWeight: 700, marginBottom: '14px' }}>Confirm your email address</h1>
        {message && <p role="status" style={{ fontSize: '13px', marginBottom: '14px' }}>{message}</p>}
        <FormError message={token ? error : 'This confirmation link is incomplete.'} />
        {!message && token && (
          <button type="button" onClick={handleConfirm} disabled={submitting} className="btn-primary" style={{ marginTop: error ? '14px' : 0, justifyContent: 'center', height: '40px', width: '100%' }}>
            {submitting ? 'Confirming...' : 'Confirm Email'}
          </button>
        )}
        <p style={{ marginTop: '18px', fontSize: '12.5px' }}>
          <Link to="/login">Go to sign in</Link>
        </p>
      </div>
    </div>
  );
};
