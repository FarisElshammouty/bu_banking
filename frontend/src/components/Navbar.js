import React from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import NotificationBell from './NotificationBell';
import {
  LayoutDashboard, CreditCard, Send, History,
  ShieldAlert, Bell, Settings, Clock, LogOut,
  TrendingUp, Building2, BarChart3, FileWarning,
  Heart, Wallet, Target, ShieldCheck, CalendarClock, Activity
} from 'lucide-react';

const Navbar = () => {
  const { user, logout, role } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  const isActive = (path) => {
    if (path === '/dashboard') return location.pathname === path ? 'active' : '';
    return location.pathname === path || location.pathname.startsWith(path + '/') ? 'active' : '';
  };

  const navItems = {
    customer: [
      { path: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { path: '/accounts', label: 'Accounts', icon: CreditCard },
      { path: '/transfer', label: 'Transfer', icon: Send },
      { path: '/scheduled-payments', label: 'Scheduled', icon: CalendarClock },
      { path: '/transactions', label: 'History', icon: History },
      { path: '/wellness', label: 'Wellness', icon: Heart },
      { path: '/budgets', label: 'Budgets', icon: Wallet },
      { path: '/goals', label: 'Goals', icon: Target },
      { path: '/settings/security', label: 'Security', icon: ShieldCheck },
    ],
    teller: [
      { path: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { path: '/accounts', label: 'All Accounts', icon: CreditCard },
      { path: '/transactions', label: 'Transactions', icon: History },
      { path: '/businesses', label: 'Businesses', icon: Building2 },
    ],
    compliance: [
      { path: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { path: '/transactions', label: 'Transactions', icon: History },
      { path: '/businesses', label: 'Businesses', icon: Building2 },
      { path: '/fraud', label: 'Fraud Center', icon: ShieldAlert },
      { path: '/fraud/alerts', label: 'Alerts', icon: Bell },
      { path: '/fraud/rules', label: 'Rules', icon: Settings },
      { path: '/fraud/pending', label: 'Pending', icon: Clock },
    ],
    admin: [
      { path: '/admin', label: 'System Health', icon: Activity },
      { path: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { path: '/accounts', label: 'Accounts', icon: CreditCard },
      { path: '/transactions', label: 'Transactions', icon: History },
      { path: '/businesses', label: 'Businesses', icon: Building2 },
      { path: '/fraud', label: 'Fraud Center', icon: ShieldAlert },
      { path: '/fraud/alerts', label: 'Alerts', icon: Bell },
      { path: '/fraud/rules', label: 'Rules', icon: Settings },
      { path: '/fraud/pending', label: 'Pending', icon: Clock },
      { path: '/reports/top-spenders', label: 'Top Spenders', icon: BarChart3 },
      { path: '/reports/sanctioned', label: 'Sanctioned', icon: FileWarning },
    ],
  };

  const links = navItems[role] || navItems.customer;
  const roleLabels = {
    customer: 'Customer',
    teller: 'Teller',
    compliance: 'Compliance',
    admin: 'Admin',
  };

  // Build initials for the avatar chip — prefer full_name, fall back
  // to fullName, then to the local part of the email. Keeps the avatar
  // useful even for seed/demo users without a profile name set.
  const displayName = user?.full_name || user?.fullName || user?.email || '';
  const initials = (() => {
    if (user?.full_name || user?.fullName) {
      const name = user.full_name || user.fullName;
      const parts = name.trim().split(/\s+/).slice(0, 2);
      return parts.map((p) => p[0]?.toUpperCase() || '').join('') || '?';
    }
    if (user?.email) return user.email[0]?.toUpperCase() || '?';
    return '?';
  })();

  return (
    <nav className="navbar" aria-label="Primary">
      <Link to="/dashboard" className="navbar-brand" aria-label="ChaseGuard home">
        Chase<span>Guard</span>
      </Link>

      <ul className="navbar-links" role="list">
        {links.map((item) => {
          const active = isActive(item.path);
          return (
            <li key={item.path}>
              <Link
                to={item.path}
                className={active}
                aria-current={active ? 'page' : undefined}
              >
                <item.icon size={16} aria-hidden="true" focusable="false" />
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>

      <div className="navbar-right">
        <NotificationBell />
        <span className="navbar-role" aria-label={`Signed in as ${roleLabels[role]}`}>
          {roleLabels[role]}
        </span>
        <span
          className="navbar-avatar"
          aria-hidden="true"
          title={displayName}
        >
          {initials}
        </span>
        <span className="navbar-user">
          {displayName}
        </span>
        <button
          className="btn-logout"
          onClick={handleLogout}
          aria-label="Log out of ChaseGuard"
        >
          <LogOut size={14} style={{ verticalAlign: 'middle', marginRight: 4 }} aria-hidden="true" focusable="false" />
          Log Out
        </button>
      </div>
    </nav>
  );
};

export default Navbar;
