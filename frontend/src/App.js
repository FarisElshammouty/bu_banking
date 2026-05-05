import React, { useEffect, useState } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { useAuth } from './context/AuthContext';
import ErrorBoundary from './components/ErrorBoundary';
import Sidebar from './components/Sidebar';
import CommandPalette from './components/CommandPalette';
import Chatbot from './components/Chatbot';
import OnboardingTour from './components/OnboardingTour';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import ForgotPasswordPage from './pages/ForgotPasswordPage';
import ResetPasswordPage from './pages/ResetPasswordPage';
import VerifyEmailPage from './pages/VerifyEmailPage';
import Dashboard from './pages/Dashboard';
import AccountsPage from './pages/AccountsPage';
import TransferPage from './pages/TransferPage';
import TransactionsPage from './pages/TransactionsPage';
import FraudDashboardPage from './pages/FraudDashboardPage';
import FraudAlertsPage from './pages/FraudAlertsPage';
import FraudRulesPage from './pages/FraudRulesPage';
import PendingTransactionsPage from './pages/PendingTransactionsPage';
import SpendingTrendsPage from './pages/SpendingTrendsPage';
import BusinessesPage from './pages/BusinessesPage';
import TopSpendersPage from './pages/TopSpendersPage';
import SanctionedReportPage from './pages/SanctionedReportPage';
import BudgetsPage from './pages/BudgetsPage';
import SavingsGoalsPage from './pages/SavingsGoalsPage';
import WellnessPage from './pages/WellnessPage';
import NotificationsPage from './pages/NotificationsPage';
import SecuritySettingsPage from './pages/SecuritySettingsPage';
import ScheduledPaymentsPage from './pages/ScheduledPaymentsPage';
import AdminDashboardPage from './pages/AdminDashboardPage';
import AdminOTPOverviewPage from './pages/AdminOTPOverviewPage';
import AdminUsersPage from './pages/AdminUsersPage';
import AdminUserDetailPage from './pages/AdminUserDetailPage';
import TellerDepositPage from './pages/TellerDepositPage';
import PaymentCardsPage from './pages/PaymentCardsPage';
import MyCardsPage from './pages/MyCardsPage';
import CardDetailPage from './pages/CardDetailPage';
import SubscriptionsPage from './pages/SubscriptionsPage';
import PayPage from './pages/PayPage';
import NetworkDirectoryPage from './pages/NetworkDirectoryPage';
import './App.css';

// Protected route wrapper
const ProtectedRoute = ({ children, allowedRoles }) => {
  const { isAuthenticated, role, bootstrapping } = useAuth();
  // While the silent-refresh round-trip is in flight on app load, we
  // don't yet know whether the user is logged in — render a tiny
  // placeholder rather than bouncing them to /login and back.
  if (bootstrapping) {
    return <div style={{ padding: 32, textAlign: 'center' }}>Loading…</div>;
  }
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (allowedRoles && !allowedRoles.includes(role)) {
    return <Navigate to="/dashboard" replace />;
  }
  return children;
};

function App() {
  const { isAuthenticated } = useAuth();
  const [paletteOpen, setPaletteOpen] = useState(false);

  // Global Cmd/Ctrl+K shortcut — mount once on the root. Ignored while
  // the user isn't authenticated (nowhere to navigate to anyway) and
  // while typing in an input/textarea (except when the palette itself
  // owns the focus).
  useEffect(() => {
    if (!isAuthenticated) return undefined;
    const handler = (e) => {
      const isCmdK = (e.key === 'k' || e.key === 'K') && (e.metaKey || e.ctrlKey);
      if (isCmdK) {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [isAuthenticated]);

  return (
    <div className={`app${isAuthenticated ? ' shell-with-sidebar' : ''}`}>
      {/* Grain overlay — subliminal texture on every surface. */}
      <div className="app-grain" aria-hidden="true" />
      {/* Skip link — first focusable element; keyboard users jump straight
          to main content without tabbing through the whole nav. */}
      <a href="#main-content" className="skip-link">Skip to main content</a>
      {isAuthenticated && (
        <>
          <Sidebar onOpenPalette={() => setPaletteOpen(true)} />
          <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
          <Chatbot />
          <OnboardingTour />
        </>
      )}
      <main
        id="main-content"
        tabIndex={-1}
        className={isAuthenticated ? 'main-content' : ''}
      >
        <ErrorBoundary>
        <Routes>
          {/* Public routes */}
          <Route
            path="/login"
            element={isAuthenticated ? <Navigate to="/dashboard" /> : <LoginPage />}
          />
          <Route
            path="/register"
            element={isAuthenticated ? <Navigate to="/dashboard" /> : <RegisterPage />}
          />

          {/* Password reset (always public — even authenticated users
              may land here from an email) */}
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />

          {/* Email verification landing page (public — token is in URL) */}
          <Route path="/verify-email" element={<VerifyEmailPage />} />

          {/* Protected routes */}
          <Route path="/dashboard" element={
            <ProtectedRoute><Dashboard /></ProtectedRoute>
          } />
          <Route path="/accounts" element={
            <ProtectedRoute><AccountsPage /></ProtectedRoute>
          } />
          <Route path="/transfer" element={
            <ProtectedRoute><TransferPage /></ProtectedRoute>
          } />
          <Route path="/transactions" element={
            <ProtectedRoute><TransactionsPage /></ProtectedRoute>
          } />

          {/* Spending trends (any authenticated user) */}
          <Route path="/spending-trends" element={
            <ProtectedRoute><SpendingTrendsPage /></ProtectedRoute>
          } />

          {/* Financial Wellness (Phase 3) */}
          <Route path="/wellness" element={
            <ProtectedRoute><WellnessPage /></ProtectedRoute>
          } />
          <Route path="/budgets" element={
            <ProtectedRoute><BudgetsPage /></ProtectedRoute>
          } />
          <Route path="/goals" element={
            <ProtectedRoute><SavingsGoalsPage /></ProtectedRoute>
          } />

          {/* Notifications (all authenticated users) */}
          <Route path="/notifications" element={
            <ProtectedRoute><NotificationsPage /></ProtectedRoute>
          } />

          {/* Security settings (2FA) */}
          <Route path="/settings/security" element={
            <ProtectedRoute><SecuritySettingsPage /></ProtectedRoute>
          } />

          {/* Scheduled/recurring payments */}
          <Route path="/scheduled-payments" element={
            <ProtectedRoute><ScheduledPaymentsPage /></ProtectedRoute>
          } />

          {/* Business management (staff only) */}
          <Route path="/businesses" element={
            <ProtectedRoute allowedRoles={['teller', 'compliance', 'admin']}>
              <BusinessesPage />
            </ProtectedRoute>
          } />

          {/* Admin-only system health dashboard */}
          <Route path="/admin" element={
            <ProtectedRoute allowedRoles={['admin']}>
              <AdminDashboardPage />
            </ProtectedRoute>
          } />

          {/* Admin OTP override console — live 2FA codes + force-disable */}
          <Route path="/admin/otp" element={
            <ProtectedRoute allowedRoles={['admin']}>
              <AdminOTPOverviewPage />
            </ProtectedRoute>
          } />

          {/* Admin user management — list + per-user detail/actions */}
          <Route path="/admin/users" element={
            <ProtectedRoute allowedRoles={['admin']}>
              <AdminUsersPage />
            </ProtectedRoute>
          } />

          {/* Teller — over-the-counter cash deposit terminal.
              Strictly teller-only by separation-of-duties policy:
              admins have user-management powers and shouldn't also
              handle cash (insider-threat hardening). */}
          <Route path="/teller/deposit" element={
            <ProtectedRoute allowedRoles={['teller']}>
              <TellerDepositPage />
            </ProtectedRoute>
          } />
          <Route path="/admin/users/:id" element={
            <ProtectedRoute allowedRoles={['admin']}>
              <AdminUserDetailPage />
            </ProtectedRoute>
          } />

          {/* Payment-card network — admin only (manages bank-level
              budget on the external NFC card lab) */}
          <Route path="/payment-cards" element={
            <ProtectedRoute allowedRoles={['admin']}>
              <PaymentCardsPage />
            </ProtectedRoute>
          } />

          {/* My Cards — customer-facing view of NFC cards issued to them */}
          <Route path="/my-cards" element={
            <ProtectedRoute>
              <MyCardsPage />
            </ProtectedRoute>
          } />
          <Route path="/my-cards/:cardId" element={
            <ProtectedRoute>
              <CardDetailPage />
            </ProtectedRoute>
          } />

          {/* Pay — cross-team payment from card */}
          <Route path="/pay" element={
            <ProtectedRoute>
              <PayPage />
            </ProtectedRoute>
          } />

          {/* Network directory — all banks on the BU payment network (admin) */}
          <Route path="/network" element={
            <ProtectedRoute allowedRoles={['admin', 'compliance']}>
              <NetworkDirectoryPage />
            </ProtectedRoute>
          } />

          {/* Subscriptions — auto-detected recurring charges (customer) */}
          <Route path="/subscriptions" element={
            <ProtectedRoute>
              <SubscriptionsPage />
            </ProtectedRoute>
          } />

          {/* Admin reports */}
          <Route path="/reports/top-spenders" element={
            <ProtectedRoute allowedRoles={['admin']}>
              <TopSpendersPage />
            </ProtectedRoute>
          } />
          <Route path="/reports/sanctioned" element={
            <ProtectedRoute allowedRoles={['admin']}>
              <SanctionedReportPage />
            </ProtectedRoute>
          } />

          {/* Fraud routes (compliance & admin only) */}
          <Route path="/fraud" element={
            <ProtectedRoute allowedRoles={['compliance', 'admin']}>
              <FraudDashboardPage />
            </ProtectedRoute>
          } />
          <Route path="/fraud/alerts" element={
            <ProtectedRoute allowedRoles={['compliance', 'admin']}>
              <FraudAlertsPage />
            </ProtectedRoute>
          } />
          <Route path="/fraud/rules" element={
            <ProtectedRoute allowedRoles={['compliance', 'admin']}>
              <FraudRulesPage />
            </ProtectedRoute>
          } />
          <Route path="/fraud/pending" element={
            <ProtectedRoute allowedRoles={['compliance', 'admin']}>
              <PendingTransactionsPage />
            </ProtectedRoute>
          } />

          {/* Default redirect */}
          <Route path="*" element={<Navigate to={isAuthenticated ? '/dashboard' : '/login'} />} />
        </Routes>
        </ErrorBoundary>
      </main>
    </div>
  );
}

export default App;
