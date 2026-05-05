import React, { useState, useEffect } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import NotificationBell from './NotificationBell';
import {
  LayoutDashboard, CreditCard, Send, History,
  ShieldAlert, Bell, Settings, Clock, LogOut,
  Building2, BarChart3, FileWarning,
  Heart, Wallet, Target, ShieldCheck, CalendarClock, Activity,
  ChevronsLeft, ChevronsRight, Search, Command, Sparkles,
  Wifi, ArrowLeftRight, Repeat, KeyRound, Users, Banknote,
} from 'lucide-react';

/**
 * Sidebar — the primary navigation surface. Vertical rail on the left,
 * collapsible to icon-only. Groups nav items by section with a small
 * caption for scanability, and surfaces the Cmd+K hint front-and-centre.
 *
 * Layout contract: the sidebar is `position: fixed`; `.app-shell` uses
 * `padding-left` of --sidebar-w to give the main content room.
 */
const NAV_BY_ROLE = {
  customer: [
    { section: 'Banking', items: [
      { path: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { path: '/accounts', label: 'Accounts', icon: CreditCard },
      { path: '/my-cards', label: 'My Cards', icon: Wifi },
      { path: '/pay', label: 'Pay', icon: Send },
      { path: '/transfer', label: 'Internal Transfer', icon: ArrowLeftRight },
      { path: '/scheduled-payments', label: 'Scheduled', icon: CalendarClock },
      { path: '/transactions', label: 'History', icon: History },
    ]},
    { section: 'Wellness', items: [
      { path: '/wellness', label: 'Overview', icon: Heart },
      { path: '/budgets', label: 'Budgets', icon: Wallet },
      { path: '/goals', label: 'Goals', icon: Target },
      { path: '/subscriptions', label: 'Subscriptions', icon: Repeat },
    ]},
    { section: 'Account', items: [
      { path: '/settings/security', label: 'Security', icon: ShieldCheck },
    ]},
  ],
  teller: [
    { section: 'Operations', items: [
      { path: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { path: '/teller/deposit', label: 'Process Deposit', icon: Banknote },
      { path: '/accounts', label: 'All Accounts', icon: CreditCard },
      { path: '/transactions', label: 'Transactions', icon: History },
      { path: '/businesses', label: 'Businesses', icon: Building2 },
    ]},
  ],
  compliance: [
    { section: 'Overview', items: [
      { path: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { path: '/transactions', label: 'Transactions', icon: History },
      { path: '/businesses', label: 'Businesses', icon: Building2 },
      { path: '/network', label: 'Network Directory', icon: Building2 },
    ]},
    { section: 'Fraud Centre', items: [
      { path: '/fraud', label: 'Overview', icon: ShieldAlert },
      { path: '/fraud/alerts', label: 'Alerts', icon: Bell },
      { path: '/fraud/rules', label: 'Rules', icon: Settings },
      { path: '/fraud/pending', label: 'Pending', icon: Clock },
    ]},
  ],
  admin: [
    { section: 'Admin', items: [
      { path: '/admin', label: 'System Health', icon: Activity },
      { path: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { path: '/accounts', label: 'Accounts', icon: CreditCard },
      { path: '/transactions', label: 'Transactions', icon: History },
      { path: '/businesses', label: 'Businesses', icon: Building2 },
      { path: '/admin/users', label: 'Manage Users', icon: Users },
      { path: '/admin/otp', label: 'OTP Override', icon: KeyRound },
    ]},
    { section: 'Payment Network', items: [
      { path: '/payment-cards', label: 'NFC Cards', icon: Wifi },
      { path: '/network', label: 'Network Directory', icon: Building2 },
    ]},
    { section: 'Fraud Centre', items: [
      { path: '/fraud', label: 'Overview', icon: ShieldAlert },
      { path: '/fraud/alerts', label: 'Alerts', icon: Bell },
      { path: '/fraud/rules', label: 'Rules', icon: Settings },
      { path: '/fraud/pending', label: 'Pending', icon: Clock },
    ]},
    { section: 'Reports', items: [
      { path: '/reports/top-spenders', label: 'Top Spenders', icon: BarChart3 },
      { path: '/reports/sanctioned', label: 'Sanctioned', icon: FileWarning },
    ]},
  ],
};

const ROLE_LABELS = {
  customer: 'Customer',
  teller: 'Teller',
  compliance: 'Compliance',
  admin: 'Admin',
};

const Sidebar = ({ onOpenPalette }) => {
  const { user, logout, role } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem('cg_sidebar_collapsed') === '1';
    } catch (_) {
      return false;
    }
  });

  useEffect(() => {
    try {
      localStorage.setItem('cg_sidebar_collapsed', collapsed ? '1' : '0');
    } catch (_) { /* storage full / disabled — ignore */ }
    document.documentElement.style.setProperty(
      '--sidebar-w',
      collapsed ? '76px' : '248px',
    );
  }, [collapsed]);

  const sections = NAV_BY_ROLE[role] || NAV_BY_ROLE.customer;

  const isActive = (path) => {
    if (path === '/dashboard') return location.pathname === path;
    return location.pathname === path || location.pathname.startsWith(`${path}/`);
  };

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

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
    <aside
      className={`sidebar ${collapsed ? 'sidebar-collapsed' : ''}`}
      aria-label="Primary navigation"
    >
      {/* Brand */}
      <div className="sidebar-brand">
        <Link to="/dashboard" className="sidebar-logo" aria-label="ChaseGuard home">
          <span className="sidebar-logo-mark" aria-hidden="true">
            <Sparkles size={18} />
          </span>
          {!collapsed && (
            <span className="sidebar-logo-text">
              Chase<span>Guard</span>
            </span>
          )}
        </Link>
        <button
          type="button"
          className="sidebar-collapse-btn"
          onClick={() => setCollapsed((c) => !c)}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          title={collapsed ? 'Expand' : 'Collapse'}
        >
          {collapsed ? <ChevronsRight size={14} /> : <ChevronsLeft size={14} />}
        </button>
      </div>

      {/* Command palette trigger — styled like a search input. */}
      <button
        type="button"
        className="sidebar-search"
        onClick={onOpenPalette}
        aria-label="Open command palette"
      >
        <Search size={14} />
        {!collapsed && (
          <>
            <span className="sidebar-search-label">Search…</span>
            <span className="sidebar-search-kbd"><Command size={11} />K</span>
          </>
        )}
      </button>

      {/* Sections */}
      <nav className="sidebar-nav">
        {sections.map((section) => (
          <div className="sidebar-section" key={section.section}>
            {!collapsed && (
              <div className="sidebar-section-title">{section.section}</div>
            )}
            <ul className="sidebar-list" role="list">
              {section.items.map((item) => {
                const active = isActive(item.path);
                return (
                  <li key={item.path}>
                    <Link
                      to={item.path}
                      className={`sidebar-link ${active ? 'is-active' : ''}`}
                      aria-current={active ? 'page' : undefined}
                      title={collapsed ? item.label : undefined}
                      data-tour={`nav-${item.path.replace(/\//g, '-').replace(/^-/, '')}`}
                    >
                      <item.icon size={17} aria-hidden="true" />
                      {!collapsed && <span>{item.label}</span>}
                      {active && <span className="sidebar-link-indicator" aria-hidden="true" />}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      {/* Footer — user chip */}
      <div className="sidebar-footer">
        <div className="sidebar-user">
          <span className="sidebar-avatar" aria-hidden="true">{initials}</span>
          {!collapsed && (
            <div className="sidebar-user-meta">
              <span className="sidebar-user-name" title={displayName}>{displayName}</span>
              <span className="sidebar-user-role">{ROLE_LABELS[role]}</span>
            </div>
          )}
        </div>
        <div className="sidebar-footer-actions">
          <NotificationBell />
          <button
            type="button"
            className="sidebar-logout"
            onClick={handleLogout}
            aria-label="Log out"
            title="Log out"
          >
            <LogOut size={15} />
          </button>
        </div>
      </div>
    </aside>
  );
};

export default Sidebar;
