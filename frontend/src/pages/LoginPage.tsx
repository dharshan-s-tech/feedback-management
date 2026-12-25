import React, { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { LogIn, ShieldCheck, Sun, Moon, UserCheck, UserPlus } from 'lucide-react';
import { apiFetch, UserProfile } from '../lib/api';
import logo from '../assets/pravartak-logo.png';
import logoLight from '../assets/pravartak-logo-light.png';
import { landingRoute } from '../lib/access';
import { useAuth } from '../context/AuthContext';
import { PasswordRules } from '../components/PasswordRules';
import { useAuthConfig, usePasswordRule } from '../lib/authConfig';
import { useStaggerEntrance } from '../lib/motion';

export const LoginPage: React.FC = () => {
  const { login, confirmLogin, refreshUser, theme, toggleTheme } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const { data: config, isError: configFailed } = useAuthConfig();
  const needsSetup = config ? config.needs_setup : configFailed ? false : null;
  const { minLength } = usePasswordRule();
  const signupTypes = config?.signup_types ?? [];
  const canRegister = signupTypes.length > 0;
  const [challengeToken, setChallengeToken] = useState('');
  const [code, setCode] = useState('');
  const [setupToken, setSetupToken] = useState('');
  const [mode, setMode] = useState<'login' | 'code' | 'register' | 'forgot'>('login');
  const [name, setName] = useState('');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [chosenType, setAccountType] = useState('');
  const accountType = chosenType || signupTypes[0]?.value;
  const [error, setError] = useState('');
  const [infoMsg, setInfoMsg] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const containerRef = useStaggerEntrance('.login-anim', [needsSetup, mode]);

  const switchMode = (next: typeof mode) => {
    setMode(next);
    setError('');
    setInfoMsg('');
    setPassword('');
    setCode('');
  };

  const enter = (user: UserProfile) =>
    navigate(landingRoute(user.role.dashboard_archetype, location.state?.from), { replace: true });

  const handleCode = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      enter(await confirmLogin(challengeToken, code.trim()));
    } catch (err: any) {
      setCode('');
      setError(err.message || 'Sign in failed');
    } finally {
      setSubmitting(false);
    }
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setInfoMsg('');
    setSubmitting(true);
    try {
      const res = await login(identifier, password);
      if (res.user) {
        enter(res.user);
      } else {
        switchMode('code');
        setChallengeToken(res.challengeToken);
      }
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
        navigate(landingRoute(res.user.role.dashboard_archetype), { replace: true });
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
      navigate(landingRoute(res.user.role.dashboard_archetype), { replace: true });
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
            <img src={theme === 'dark' ? logoLight : logo} alt="IITM Pravartak" style={{ height: '42px', width: 'auto', display: 'block' }} />
            <div>
              <div style={{ fontSize: '18px', fontWeight: 700, letterSpacing: '-0.02em' }}>Opsdesk</div>
              <div style={{ fontSize: '11px', color: 'var(--text-subtle)' }}>Feedback & ticket tracking</div>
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
              <div role="alert" style={{ padding: '10px 12px', borderRadius: '6px', backgroundColor: 'var(--urgent-bg)', color: 'var(--urgent-text)', fontSize: '12.5px', marginBottom: '14px', fontWeight: 500 }}>
                {error}
              </div>
            )}

            <form onSubmit={handleInitialSetup} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              <div>
                <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Full Name</label>
                <input type="text" autoComplete="name" aria-label="Full Name" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
              </div>
              <div>
                <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Username (optional)</label>
                <input type="text" autoComplete="username" aria-label="Username (optional)" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Generated when left empty" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
              </div>
              <div>
                <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Super Admin Email</label>
                <input type="email" autoComplete="email" aria-label="Email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="admin@company.com" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
              </div>
              <div>
                <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Password</label>
                <input type="password" autoComplete="new-password" aria-label="Password" required minLength={minLength} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
                    <PasswordRules value={password} />
              </div>
              {config?.setup_token_required && (
                <div>
                  <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Setup Token</label>
                  <input type="password" aria-label="Setup Token" required value={setupToken} onChange={(e) => setSetupToken(e.target.value)} placeholder="SETUP_TOKEN from the server configuration" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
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
                  onClick={() => switchMode('login')}
                  className={mode === 'login' ? 'btn-primary' : 'btn-secondary'}
                  style={{ justifyContent: 'center', border: 'none', boxShadow: 'none' }}
                >
                  <LogIn size={14} /> Sign In
                </button>
                <button
                  type="button"
                  onClick={() => switchMode('register')}
                  className={mode === 'register' ? 'btn-primary' : 'btn-secondary'}
                  style={{ justifyContent: 'center', border: 'none', boxShadow: 'none' }}
                >
                  <UserPlus size={14} /> Register
                </button>
              </div>
            )}

            {error && (
              <div role="alert" style={{ padding: '10px 12px', borderRadius: '6px', backgroundColor: 'var(--urgent-bg)', color: 'var(--urgent-text)', fontSize: '12.5px', marginBottom: '14px', fontWeight: 500 }}>
                {error}
              </div>
            )}

            {infoMsg && (
              <div role="status" style={{ padding: '10px 12px', borderRadius: '6px', backgroundColor: 'var(--resolved-bg)', color: 'var(--resolved-text)', fontSize: '12.5px', marginBottom: '14px', fontWeight: 500 }}>
                {infoMsg}
              </div>
            )}

            {mode === 'login' ? (
              <>
                <h1 style={{ fontSize: '20px', fontWeight: 700, marginBottom: '4px' }}>Sign in to your workspace</h1>
                <p style={{ fontSize: '12.5px', color: 'var(--text-subtle)', marginBottom: '18px' }}>
                  Use your email address or username.
                </p>

                <form onSubmit={handleLogin} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Email or Username</label>
                    <input type="text" autoComplete="username" aria-label="Email or Username" required value={identifier} onChange={(e) => setIdentifier(e.target.value)} placeholder="username or you@company.com" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '5px' }}>Password</label>
                    <input type="password" autoComplete="current-password" aria-label="Password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  <button type="submit" disabled={submitting} className="btn-primary" style={{ justifyContent: 'center', height: '40px', marginTop: '4px' }}>
                    <LogIn size={15} />
                    <span>{submitting ? 'Signing in...' : 'Sign In'}</span>
                  </button>
                  <button type="button" onClick={() => switchMode('forgot')} style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: '12.5px', color: 'var(--primary)' }}>
                    Forgot password?
                  </button>
                </form>
              </>
            ) : mode === 'code' ? (
              <>
                <h1 style={{ fontSize: '20px', fontWeight: 700, marginBottom: '4px' }}>Two-factor sign-in</h1>
                <p style={{ fontSize: '12.5px', color: 'var(--text-subtle)', marginBottom: '18px' }}>
                  Enter the code from your authenticator app, or one of your recovery codes.
                </p>
                <form onSubmit={handleCode} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                  <input type="text" autoComplete="one-time-code" aria-label="Authentication or recovery code" autoFocus required value={code} onChange={(e) => setCode(e.target.value)} className="font-mono" style={{ width: '100%', height: '38px', padding: '0 12px', fontSize: '15px' }} />
                  <button type="submit" disabled={submitting} className="btn-primary" style={{ justifyContent: 'center', height: '40px' }}>
                    {submitting ? 'Checking...' : 'Verify'}
                  </button>
                  <button type="button" onClick={() => switchMode('login')} className="btn-secondary" style={{ justifyContent: 'center' }}>
                    Back to sign in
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
                  <button type="button" onClick={() => switchMode('login')} className="btn-secondary" style={{ justifyContent: 'center' }}>
                    Back to sign in
                  </button>
                </form>
              </>
            ) : (
              <>
                <h1 style={{ fontSize: '20px', fontWeight: 700, marginBottom: '4px' }}>Create an account</h1>
                <p style={{ fontSize: '12.5px', color: 'var(--text-subtle)', marginBottom: '16px' }}>
                  You will get access to projects once an administrator assigns them to you.
                </p>

                <form onSubmit={handleRegister} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Full Name</label>
                    <input type="text" autoComplete="name" aria-label="Full Name" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" style={{ width: '100%', height: '36px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Username (optional)</label>
                    <input type="text" autoComplete="username" aria-label="Username (optional)" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Can be used to sign in" style={{ width: '100%', height: '36px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Email</label>
                    <input type="email" autoComplete="email" aria-label="Email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" style={{ width: '100%', height: '36px', padding: '0 12px', fontSize: '13px' }} />
                  </div>
                  {signupTypes.length > 1 && (
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Account Type</label>
                    <select aria-label="Account Type" value={accountType} onChange={(e) => setAccountType(e.target.value)} style={{ width: '100%', height: '36px', padding: '0 10px', fontSize: '13px' }}>
                      {signupTypes.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                    </select>
                  </div>
                  )}
                  <div>
                    <label style={{ fontSize: '11.5px', fontWeight: 600, color: 'var(--text-subtle)', display: 'block', marginBottom: '4px' }}>Password</label>
                    <input type="password" autoComplete="new-password" aria-label="Password" required minLength={minLength} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" style={{ width: '100%', height: '36px', padding: '0 12px', fontSize: '13px' }} />
                    <PasswordRules value={password} />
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
          <span>Project-scoped access</span>
        </div>
      </div>
    </div>
  );
};
