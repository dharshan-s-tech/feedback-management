import React, { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { LogIn, ShieldCheck, Layers, Sun, Moon, UserCheck, UserPlus } from 'lucide-react';
import { apiFetch, Archetype, UserProfile } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useAuthConfig } from '../lib/authConfig';
import { useStaggerEntrance } from '../lib/motion';

export const defaultRouteForArchetype = (archetype: Archetype): string => {
  switch (archetype) {
    case 'admin':
      return '/admin';
    case 'business_support':
      return '/support';
    case 'developer':
      return '/dev';
    case 'client':
      return '/client';
  }
};

export const LoginPage: React.FC = () => {
  const { login, refreshUser, theme, toggleTheme } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const { data: config, isError: configFailed } = useAuthConfig();
  const needsSetup = config ? config.needs_setup : configFailed ? false : null;
  const minLength = config?.password_min_length ?? 10;
  const canRegister = Boolean(config?.allow_client_signup || config?.allow_staff_signup);
  const [setupToken, setSetupToken] = useState('');
  const [mode, setMode] = useState<'login' | 'register' | 'forgot'>('login');
  const [name, setName] = useState('');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [chosenType, setAccountType] = useState<'client' | 'developer' | 'business_support'>('client');
  const accountType = chosenType === 'client' && config && !config.allow_client_signup ? 'developer' : chosenType;
  const [error, setError] = useState('');
  const [infoMsg, setInfoMsg] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const containerRef = useStaggerEntrance('.login-anim', [needsSetup, mode]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setInfoMsg('');
    setSubmitting(true);
    try {
      const user = await login(identifier, password);
      navigate(location.state?.from || defaultRouteForArchetype(user.role.dashboard_archetype), { replace: true });
    } catch (err: any) {
      setError(err.message || 'Sign in failed');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setInfoMsg('');
    setSubmitting(true);
    try {
      const res = await apiFetch<{
        status: string;
        pending_approval: boolean;
        message?: string;
        user?: UserProfile;
      }>('/auth/register', {
        method: 'POST',
        body: JSON.stringify({
          name,
          username: username.trim() || undefined,
          email,
          password,
          account_type: accountType,
        }),
      });

      if (!res.user) {
        setInfoMsg(res.message || 'Registration submitted. Awaiting Admin approval.');
        setMode('login');
        setPassword('');
      } else {
        await refreshUser();
        navigate(defaultRouteForArchetype(res.user.role.dashboard_archetype), { replace: true });
      }
    } catch (err: any) {
      setError(err.message || 'Registration failed');
    } finally {
      setSubmitting(false);
    }
  };

  const handleForgot = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setInfoMsg('');
    setSubmitting(true);
    try {
      await apiFetch('/auth/forgot-password', { method: 'POST', body: JSON.stringify({ email }) });
      setInfoMsg('If an account exists for that address, a reset link is on its way.');
      setMode('login');
    } catch (err: any) {
      setError(err.message || 'Request failed');
    } finally {
      setSubmitting(false);
    }
  };

  const handleInitialSetup = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const res = await apiFetch<{ user: UserProfile }>('/auth/setup-admin', {
        method: 'POST',
        body: JSON.stringify({ name, username: username.trim() || undefined, email, password, setup_token: setupToken || undefined }),
      });
      await refreshUser();
      navigate(defaultRouteForArchetype(res.user.role.dashboard_archetype), { replace: true });
    } catch (err: any) {
      setError(err.message || 'Setup failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      ref={containerRef}
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '24px',
        background:
          theme === 'dark'
            ? 'radial-gradient(circle at top right, #3B291D 0%, #19110C 60%)'
            : 'radial-gradient(circle at top right, #E7D8C3 0%, #F5EFE6 60%)',
      }}
    >
      <div className="ops-card login-anim" style={{ width: '100%', maxWidth: '470px', padding: '32px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <div
              style={{
                width: '38px',
                height: '38px',
                borderRadius: '10px',
                backgroundColor: 'var(--primary)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#FCF9F4',
              }}
            >
              <Layers size={19} />
            </div>
            <div>
              <div style={{ fontSize: '18px', fontWeight: 700, letterSpacing: '-0.02em' }}>Opsdesk</div>
              <div style={{ fontSize: '11px', color: 'var(--text-subtle)' }}>Dynamic Multi-Space Ticketing</div>
            </div>
          </div>
          <button aria-label="Toggle theme" onClick={toggleTheme} className="btn-secondary" type="button" style={{ padding: '6px 10px' }}>
            {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />}
          </button>
        </div>

        {needsSetup === null ? (
          <div style={{ padding: '24px 0', textAlign: 'center', fontSize: '13px', color: 'var(--text-subtle)' }}>
            Checking workspace status...
          </div>
        ) : needsSetup ? (
          <>
            <h1 style={{ fontSize: '21px', fontWeight: 700, marginBottom: '6px' }}>Initialize Fresh Workspace</h1>
            <p style={{ fontSize: '13px', color: 'var(--text-subtle)', marginBottom: '20px' }}>
              No users or projects exist yet. Create your first <strong>Super Admin</strong> account to start from scratch.
            </p>

            {error && (
              <div style={{ padding: '10px 12px', borderRadius: '6px', backgroundColor: 'var(--urgent-bg)', color: 'var(--urgent-text)', fontSize: '12.5px', marginBottom: '14px', fontWeight: 500 }}>
                {error}
              </div>
            )}

            <form onSubmit={handleInitialSetup} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              <div>
                <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Full Name</label>
                <input type="text" autoComplete="name" aria-label="Full Name" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
              </div>
              <div>
                <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>User ID (Optional)</label>
                <input type="text" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="e.g. akilan (auto-generated if blank)" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
              </div>
              <div>
                <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Super Admin Email</label>
                <input type="email" autoComplete="email" aria-label="Email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="admin@company.com" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
              </div>
              <div>
                <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Password (min {minLength} characters)</label>
                <input type="password" autoComplete="new-password" aria-label="Password" required minLength={minLength} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
              </div>
              {config?.setup_token_required && (
                <div>
                  <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Setup Token</label>
                  <input type="password" required value={setupToken} onChange={(e) => setSetupToken(e.target.value)} placeholder="SETUP_TOKEN from the server configuration" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
                </div>
              )}
              <button type="submit" disabled={submitting} className="btn-primary" style={{ justifyContent: 'center', height: '40px', marginTop: '4px' }}>
                <UserCheck size={15} />
                <span>{submitting ? 'Creating workspace...' : 'Create Super Admin & Start'}</span>
              </button>
            </form>
          </>
        ) : (
          <>
            {/* Sign In / Register Switcher */}
            {canRegister && (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '6px', padding: '4px', backgroundColor: 'var(--bg-card-subtle)', borderRadius: '8px', marginBottom: '18px' }}>
                <button
                  type="button"
                  onClick={() => { setMode('login'); setError(''); }}
                  className={mode === 'login' ? 'btn-primary' : 'btn-secondary'}
                  style={{ justifyContent: 'center', border: 'none', boxShadow: 'none' }}
                >
                  <LogIn size={14} /> Sign In
                </button>
                <button
                  type="button"
                  onClick={() => { setMode('register'); setError(''); setInfoMsg(''); }}
                  className={mode === 'register' ? 'btn-primary' : 'btn-secondary'}
                  style={{ justifyContent: 'center', border: 'none', boxShadow: 'none' }}
                >
                  <UserPlus size={14} /> Register
                </button>
              </div>
            )}

            {error && (
              <div style={{ padding: '10px 12px', borderRadius: '6px', backgroundColor: 'var(--urgent-bg)', color: 'var(--urgent-text)', fontSize: '12.5px', marginBottom: '14px', fontWeight: 500 }}>
                {error}
              </div>
            )}

            {infoMsg && (
              <div style={{ padding: '10px 12px', borderRadius: '6px', backgroundColor: 'var(--resolved-bg)', color: 'var(--resolved-text)', fontSize: '12.5px', marginBottom: '14px', fontWeight: 500 }}>
                {infoMsg}
              </div>
            )}

            {mode === 'login' ? (
              <>
                <h1 style={{ fontSize: '20px', fontWeight: 700, marginBottom: '4px' }}>Sign in to your workspace</h1>
                <p style={{ fontSize: '12.5px', color: 'var(--text-subtle)', marginBottom: '18px' }}>
                  Automatically routes to your Admin, Business Support, Developer, or Client dashboard.
                </p>

                <form onSubmit={handleLogin} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>User ID or Email</label>
                    <input type="text" autoComplete="username" aria-label="User ID or Email" required value={identifier} onChange={(e) => setIdentifier(e.target.value)} placeholder="username or you@company.com" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Password</label>
                    <input type="password" autoComplete="current-password" aria-label="Password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  <button type="submit" disabled={submitting} className="btn-primary" style={{ justifyContent: 'center', height: '40px', marginTop: '4px' }}>
                    <LogIn size={15} />
                    <span>{submitting ? 'Signing in...' : 'Sign In'}</span>
                  </button>
                  <button type="button" onClick={() => { setMode('forgot'); setError(''); setInfoMsg(''); }} style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: '12.5px', color: 'var(--primary)' }}>
                    Forgot password?
                  </button>
                </form>
              </>
            ) : mode === 'forgot' ? (
              <>
                <h1 style={{ fontSize: '20px', fontWeight: 700, marginBottom: '4px' }}>Reset your password</h1>
                <p style={{ fontSize: '12.5px', color: 'var(--text-subtle)', marginBottom: '18px' }}>
                  Enter your account email and we will send you a reset link.
                </p>
                <form onSubmit={handleForgot} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Email</label>
                    <input type="email" autoComplete="email" aria-label="Email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  <button type="submit" disabled={submitting} className="btn-primary" style={{ justifyContent: 'center', height: '40px' }}>
                    {submitting ? 'Sending...' : 'Send Reset Link'}
                  </button>
                  <button type="button" onClick={() => { setMode('login'); setError(''); }} className="btn-secondary" style={{ justifyContent: 'center' }}>
                    Back to sign in
                  </button>
                </form>
              </>
            ) : (
              <>
                <h1 style={{ fontSize: '20px', fontWeight: 700, marginBottom: '4px' }}>Create an account</h1>
                <p style={{ fontSize: '12.5px', color: 'var(--text-subtle)', marginBottom: '16px' }}>
                  Internal staff accounts require Admin approval.
                </p>

                <form onSubmit={handleRegister} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Full Name</label>
                    <input type="text" autoComplete="name" aria-label="Full Name" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" style={{ width: '100%', height: '36px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>User ID (Optional)</label>
                    <input type="text" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="e.g. johndoe (can be used to sign in)" style={{ width: '100%', height: '36px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Email</label>
                    <input type="email" autoComplete="email" aria-label="Email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" style={{ width: '100%', height: '36px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Account Type</label>
                    <select value={accountType} onChange={(e) => setAccountType(e.target.value as any)} style={{ width: '100%', height: '36px', padding: '0 10px', fontSize: '13px' }}>
                      {config?.allow_client_signup && <option value="client">Client (External Portal)</option>}
                      {config?.allow_staff_signup && (
                        <>
                          <option value="developer">Developer (Dev Workspace — Requires Admin Approval)</option>
                          <option value="business_support">Business Support (Support Hub — Requires Admin Approval)</option>
                        </>
                      )}
                    </select>
                  </div>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Password (min {minLength} characters)</label>
                    <input type="password" autoComplete="new-password" aria-label="Password" required minLength={minLength} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" style={{ width: '100%', height: '36px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  <button type="submit" disabled={submitting} className="btn-primary" style={{ justifyContent: 'center', height: '40px', marginTop: '4px' }}>
                    <UserPlus size={15} />
                    <span>{submitting ? 'Registering...' : 'Register Account'}</span>
                  </button>
                </form>
              </>
            )}
          </>
        )}

        <div style={{ marginTop: '20px', paddingTop: '16px', borderTop: '1px solid var(--border-subtle)', display: 'flex', alignItems: 'center', gap: '8px', fontSize: '11.5px', color: 'var(--text-subtle)' }}>
          <ShieldCheck size={14} color="var(--primary)" />
          <span>100% manual bug tracking · Project-scoped access · ClamAV guarded</span>
        </div>
      </div>
    </div>
  );
};
