import React, { useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { ShieldCheck } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useSubmit } from '../lib/useSubmit';
import { FormError } from './Feedback';
import { Field } from './Modal';

const post = <T,>(path: string, body: unknown) => apiFetch<T>(`/auth/2fa/${path}`, { method: 'POST', body: JSON.stringify(body) });

/** Turns two-factor sign-in on or off and shows new recovery codes once. */
export const TwoFactorPanel: React.FC = () => {
  const { user, refreshUser } = useAuth();
  const { submit, submitting, error, setError } = useSubmit();
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);

  if (!user) return null;
  const state = user.two_factor;

  const reset = () => {
    setPassword('');
    setCode('');
    setSetup(null);
    setError('');
  };

  const start = () =>
    submit(async () => {
      setSetup(await post('setup', { password }));
      setPassword('');
    });

  // The profile is reloaded only after the codes were saved: the page may change with it
  const showCodes = (path: 'enable' | 'recovery-codes', body: unknown) =>
    submit(async () => {
      const res = await post<{ recovery_codes: string[] }>(path, body);
      reset();
      setRecoveryCodes(res.recovery_codes);
    });

  const disable = () =>
    submit(async () => {
      await post('disable', { password, code: code.trim() });
      reset();
      await refreshUser();
    });

  const finish = () =>
    submit(async () => {
      await refreshUser();
      setRecoveryCodes([]);
    });

  const passwordField = (
    <Field label="Current password *">
      <input type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
    </Field>
  );
  const codeField = (label: string) => (
    <Field label={label}>
      <input required autoComplete="one-time-code" className="font-mono" value={code} onChange={(e) => setCode(e.target.value)} />
    </Field>
  );
  const form = (onSubmit: () => void, children: React.ReactNode) => (
    <form
      style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      {children}
    </form>
  );
  const buttons = { display: 'flex', gap: '8px', flexWrap: 'wrap' } as const;

  const copyCodes = () =>
    submit(async () => {
      try {
        await navigator.clipboard.writeText(recoveryCodes.join('\n'));
        setCopied(true);
      } catch {
        throw new Error('Your browser does not allow copying here. Select the codes and copy them by hand.');
      }
    });

  let body: React.ReactNode;
  if (recoveryCodes.length > 0) {
    body = (
      <>
        <p>
          Save these recovery codes somewhere safe. Each one works once if you lose your authenticator app. They are{' '}
          <strong>not shown again</strong>.
        </p>
        <pre className="font-mono" style={{ padding: '12px', borderRadius: '8px', backgroundColor: 'var(--bg-card-subtle)', fontSize: '13px', lineHeight: 1.7 }}>
          {recoveryCodes.join('\n')}
        </pre>
        <div style={buttons}>
          <button type="button" className="btn-secondary" onClick={copyCodes}>{copied ? 'Copied' : 'Copy'}</button>
          <button type="button" className="btn-primary" disabled={submitting} onClick={finish}>I have saved them</button>
        </div>
      </>
    );
  } else if (state.enabled) {
    body = form(
      () => showCodes('recovery-codes', { password, code: code.trim() }),
      <>
        <p>
          Two-factor sign-in is <strong>on</strong>. You have {state.recovery_codes_left} recovery code(s) left.
        </p>
        {passwordField}
        {codeField('Authentication or recovery code *')}
        <div style={buttons}>
          <button type="submit" disabled={submitting} className="btn-secondary">New recovery codes</button>
          {!state.required && (
            <button type="button" disabled={submitting || !password || !code} onClick={disable} className="btn-danger">Turn off</button>
          )}
        </div>
      </>
    );
  } else if (!state.available) {
    body = <p>Two-factor sign-in is switched off on this server.</p>;
  } else if (setup) {
    body = form(
      () => showCodes('enable', { code: code.trim() }),
      <>
        <p>Scan this with Google Authenticator, Microsoft Authenticator or a similar app, then enter the code it shows.</p>
        <div style={{ padding: '12px', backgroundColor: '#fff', borderRadius: '8px', width: 'fit-content' }}>
          <QRCodeSVG value={setup.otpauth_uri} size={176} title="QR code for your authenticator app" />
        </div>
        <details style={{ fontSize: '12px' }}>
          <summary style={{ cursor: 'pointer' }}>Can't scan? Enter the key by hand</summary>
          <p style={{ marginTop: '6px' }}><code style={{ wordBreak: 'break-all' }}>{setup.secret}</code></p>
        </details>
        {codeField('Code from the app *')}
        <div style={buttons}>
          <button type="button" className="btn-secondary" onClick={reset}>Cancel</button>
          <button type="submit" disabled={submitting} className="btn-primary">{submitting ? 'Checking...' : 'Turn on'}</button>
        </div>
      </>
    );
  } else {
    body = form(
      start,
      <>
        <p>Protect your account with a code from an authenticator app in addition to your password.</p>
        {passwordField}
        <div>
          <button type="submit" disabled={submitting} className="btn-primary">Set up</button>
        </div>
      </>
    );
  }

  return (
    <div className="ops-card" style={{ padding: '24px', fontSize: '13px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
      <h2 style={{ fontSize: '16px', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '8px' }}>
        <ShieldCheck size={16} color="var(--primary)" /> Two-Factor Sign-In
      </h2>
      <FormError message={error} />
      {body}
    </div>
  );
};

/** Shown instead of the app while the server requires two-factor sign-in and it is not set up yet. */
export const TwoFactorSetupPage: React.FC = () => {
  const { logout } = useAuth();
  return (
    <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '24px' }}>
      <div style={{ width: '100%', maxWidth: '460px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
        <p style={{ fontSize: '13px' }}>Your organization requires two-factor sign-in for this account. Set it up to continue.</p>
        <TwoFactorPanel />
        <button type="button" className="btn-secondary" style={{ alignSelf: 'flex-start' }} onClick={logout}>Sign out</button>
      </div>
    </div>
  );
};
