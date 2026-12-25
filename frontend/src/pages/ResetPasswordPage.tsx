import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { apiFetch } from '../lib/api';
import { PasswordRules } from '../components/PasswordRules';
import { usePasswordRule } from '../lib/authConfig';

export const ResetPasswordPage: React.FC = () => {
  // The token travels in the URL fragment, so it never reaches server logs or referrers
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('token') || '');
  const { minLength } = usePasswordRule();
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState(token ? '' : 'This reset link is incomplete. Request a new one.');
  const [done, setDone] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (password !== confirm) {
      setError('The passwords do not match.');
      return;
    }
    setError('');
    setSubmitting(true);
    try {
      await apiFetch('/auth/reset-password', {
        method: 'POST',
        body: JSON.stringify({ token, new_password: password }),
      });
      window.history.replaceState(null, '', window.location.pathname);
      setDone(true);
    } catch (err: any) {
      setError(err.message || 'Reset failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '24px' }}>
      <div className="ops-card" style={{ width: '100%', maxWidth: '420px', padding: '32px' }}>
        <h1 style={{ fontSize: '20px', fontWeight: 700, marginBottom: '14px' }}>Choose a new password</h1>
        {error && <p role="alert" style={{ color: 'var(--urgent-text)', fontSize: '13px', marginBottom: '14px' }}>{error}</p>}
        {done ? (
          <p style={{ fontSize: '13px' }}>Your password was changed and all other sessions were signed out.</p>
        ) : (
          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <label className="ops-label">
              New password
              <input type="password" className="ops-input" autoComplete="new-password" required minLength={minLength} value={password} onChange={(e) => setPassword(e.target.value)} />
            </label>
            <PasswordRules value={password} />
            <label className="ops-label">
              Confirm new password
              <input type="password" className="ops-input" autoComplete="new-password" required minLength={minLength} value={confirm} onChange={(e) => setConfirm(e.target.value)} />
            </label>
            <button type="submit" disabled={submitting || !token} className="btn-primary" style={{ justifyContent: 'center', height: '40px' }}>
              {submitting ? 'Saving...' : 'Set New Password'}
            </button>
          </form>
        )}
        <p style={{ marginTop: '18px', fontSize: '12.5px' }}>
          <Link to="/login">Go to sign in</Link>
        </p>
      </div>
    </div>
  );
};
