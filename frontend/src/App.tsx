import React, { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider, useAuth } from './context/AuthContext';
import { AppShell } from './components/AppShell';
import { ConfirmProvider } from './components/ConfirmDialog';
import { DynamicTicketModal } from './components/DynamicTicketModal';
import { TicketDetailDrawer } from './components/TicketDetailDrawer';
import { LoginPage } from './pages/LoginPage';
import { AdminConsolePage } from './pages/AdminConsolePage';
import { BusinessSupportHubPage } from './pages/BusinessSupportHubPage';
import { ClientPortalPage, DeveloperWorkspacePage } from './pages/RoleHomePages';
import { PeopleAndTeamsPage } from './pages/PeopleAndTeamsPage';
import { SettingsAndLogsPage } from './pages/SettingsAndLogsPage';
import { ProfilePage } from './pages/ProfilePage';
import { TwoFactorSetupPage } from './components/TwoFactorPanel';
import { ResetPasswordPage } from './pages/ResetPasswordPage';
import { VerifyEmailPage } from './pages/VerifyEmailPage';
import { landingRoute, PAGE_PERMISSIONS } from './lib/access';
import { ApiError, apiFetch, TicketRow } from './lib/api';

// Brings the chart library with it, so it only loads when somebody opens the ticket list
const FeedbackWorkspacePage = lazy(() =>
  import('./pages/FeedbackWorkspacePage').then((m) => ({ default: m.FeedbackWorkspacePage }))
);

const ProjectDetailPage = lazy(() => import('./pages/ProjectDetailPage').then((m) => ({ default: m.ProjectDetailPage })));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      retry: 1,
    },
  },
});

const RedirectToLogin: React.FC = () => {
  const { pathname } = useLocation();
  return <Navigate to="/login" replace state={{ from: pathname }} />;
};

// Emails link to /tickets/<number>: open that ticket on top of the feedback list
const TicketLink: React.FC<{ onOpen: (id: string) => void; onMissing: () => void }> = ({ onOpen, onMissing }) => {
  const { ticketNumber = '' } = useParams();
  const navigate = useNavigate();
  useEffect(() => {
    let active = true;
    apiFetch<{ data: TicketRow[] }>(`/tickets?page_size=50&search=${encodeURIComponent(ticketNumber)}`)
      .then((res) => res.data.find((t) => t.ticket_number.toLowerCase() === ticketNumber.toLowerCase()))
      .catch(() => undefined)
      .then((ticket) => {
        if (!active) return;
        if (ticket) onOpen(ticket.id);
        else onMissing();
        navigate('/feedback', { replace: true });
      });
    return () => {
      active = false;
    };
    // Runs once per link; the callbacks are recreated on every render
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ticketNumber]);
  return null;
};

const NoAccess: React.FC<{ to: string; onRedirect: () => void }> = ({ to, onRedirect }) => {
  useEffect(() => {
    onRedirect();
    // Only once, when the redirect happens
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return <Navigate to={to} replace />;
};

const AuthenticatedApp: React.FC = () => {
  const { user, loading, hasPermission, previewRole } = useAuth();
  const location = useLocation();
  const [raiseModalProjectId, setRaiseModalProjectId] = useState<string | null | undefined>(undefined);
  const [selectedTicketId, setSelectedTicketId] = useState<string | null>(null);
  const [toastMsg, setToastMsg] = useState('');

  const [toastIsError, setToastIsError] = useState(false);
  const toastTimer = useRef<number | undefined>(undefined);

  const showToast = (msg: string, isError = false) => {
    window.clearTimeout(toastTimer.current);
    setToastMsg(msg);
    setToastIsError(isError);
    toastTimer.current = window.setTimeout(() => setToastMsg(''), isError ? 7000 : 3200);
  };

  // Any API error that a form does not handle itself is shown here instead of being lost
  useEffect(() => {
    const onRejection = (ev: PromiseRejectionEvent) => {
      if (!(ev.reason instanceof ApiError)) return;
      ev.preventDefault();
      showToast(ev.reason.message, true);
    };
    window.addEventListener('unhandledrejection', onRejection);
    return () => window.removeEventListener('unhandledrejection', onRejection);
  }, []);

  if (loading) {
    return (
      <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-subtle)' }}>
        Loading workspace...
      </div>
    );
  }

  if (location.pathname === '/reset-password') return <ResetPasswordPage />;
  if (location.pathname === '/verify-email') return <VerifyEmailPage />;

  if (!user) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="*" element={<RedirectToLogin />} />
      </Routes>
    );
  }

  if (user.two_factor.setup_required) return <TwoFactorSetupPage />;

  const homeRoute = landingRoute(user.role.dashboard_archetype);
  const archetype = user.role.dashboard_archetype;

  const guard = (
    allowed: Array<'admin' | 'business_support' | 'developer' | 'client'>,
    element: React.ReactElement,
    permissions: string[] = []
  ) =>
    allowed.includes(archetype) || (archetype !== 'client' && permissions.some(hasPermission)) ? (
      element
    ) : (
      <NoAccess to={homeRoute} onRedirect={() => previewRole || showToast('Your account has no access to that page', true)} />
    );

  return (
    <AppShell onRaiseTicket={() => setRaiseModalProjectId(null)} onSelectTicket={setSelectedTicketId}>
      <Routes>
        <Route path="/login" element={<Navigate to={landingRoute(archetype, location.state?.from)} replace />} />
        <Route path="/admin" element={guard(['admin'], <AdminConsolePage onSelectTicket={setSelectedTicketId} />, PAGE_PERMISSIONS.admin)} />
        <Route path="/support" element={guard(['admin', 'business_support'], <BusinessSupportHubPage />)} />
        <Route path="/dev" element={guard(['developer'], <DeveloperWorkspacePage onSelectTicket={(id) => setSelectedTicketId(id)} />)} />
        <Route
          path="/client"
          element={guard(
            ['client'],
            <ClientPortalPage
              onRaiseForProject={(pid) => setRaiseModalProjectId(pid)}
              onSelectTicket={(id) => setSelectedTicketId(id)}
            />
          )}
        />
        <Route path="/feedback" element={
            <Suspense fallback={<p role="status">Loading tickets...</p>}>
              <FeedbackWorkspacePage onSelectTicket={(id) => setSelectedTicketId(id)} />
            </Suspense>
          } />
        <Route path="/projects/:projectSlug" element={
            <Suspense fallback={<p role="status">Loading project...</p>}>
              <ProjectDetailPage onSelectTicket={setSelectedTicketId} onRaiseForProject={setRaiseModalProjectId} />
            </Suspense>
          } />
        <Route
          path="/tickets/:ticketNumber"
          element={<TicketLink onOpen={setSelectedTicketId} onMissing={() => showToast('Ticket not found or not accessible', true)} />}
        />
        <Route path="/people" element={guard(['admin'], <PeopleAndTeamsPage />, PAGE_PERMISSIONS.people)} />
        <Route path="/settings" element={guard(['admin'], <SettingsAndLogsPage />, PAGE_PERMISSIONS.settings)} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/config" element={<Navigate to="/admin" replace />} />
        <Route path="/audit" element={<Navigate to="/settings" replace />} />
        <Route path="*" element={<Navigate to={homeRoute} replace />} />
      </Routes>

      {raiseModalProjectId !== undefined && (
        <DynamicTicketModal
          defaultProjectId={raiseModalProjectId || undefined}
          onClose={() => setRaiseModalProjectId(undefined)}
          onCreated={(num) => showToast(`Ticket #${num} created`)}
        />
      )}

      {selectedTicketId && (
        <TicketDetailDrawer
          ticketId={selectedTicketId}
          onClose={() => setSelectedTicketId(null)}
          onChanged={() => showToast('Ticket updated')}
        />
      )}

      {toastMsg && (
        <div
          className="ops-card"
          role={toastIsError ? 'alert' : 'status'}
          style={{
            position: 'fixed',
            bottom: '22px',
            right: '24px',
            zIndex: 9999,
            padding: '10px 16px',
            borderColor: toastIsError ? 'var(--urgent-dot)' : 'var(--resolved-dot)',
            fontWeight: 600,
            fontSize: '13px',
          }}
        >
          {toastMsg}
        </div>
      )}
    </AppShell>
  );
};

export const App: React.FC = () => {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <ConfirmProvider>
            <AuthenticatedApp />
          </ConfirmProvider>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
};

export default App;
