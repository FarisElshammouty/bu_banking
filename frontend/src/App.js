import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { useAuth } from './context/AuthContext';
import Navbar from './components/Navbar';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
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
import './App.css';

// Protected route wrapper
const ProtectedRoute = ({ children, allowedRoles }) => {
  const { isAuthenticated, role } = useAuth();
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (allowedRoles && !allowedRoles.includes(role)) {
    return <Navigate to="/dashboard" replace />;
  }
  return children;
};

function App() {
  const { isAuthenticated } = useAuth();

  return (
    <div className="app">
      {isAuthenticated && <Navbar />}
      <main className={isAuthenticated ? 'main-content' : ''}>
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

          {/* Business management (staff only) */}
          <Route path="/businesses" element={
            <ProtectedRoute allowedRoles={['teller', 'compliance', 'admin']}>
              <BusinessesPage />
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
      </main>
    </div>
  );
}

export default App;
