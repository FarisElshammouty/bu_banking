import React from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import {
  LayoutDashboard, CreditCard, Send, History,
  ShieldAlert, Bell, Settings, Clock, LogOut,
  TrendingUp, Building2, BarChart3, FileWarning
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
      { path: '/transactions', label: 'History', icon: History },
      { path: '/spending-trends', label: 'Trends', icon: TrendingUp },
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

  return (
    <nav className="navbar">
      <Link to="/dashboard" className="navbar-brand">
        Chase<span>Guard</span>
      </Link>

      <div className="navbar-links">
        {links.map((item) => (
          <Link key={item.path} to={item.path} className={isActive(item.path)}>
            <item.icon size={16} />
            {item.label}
          </Link>
        ))}
      </div>

      <div className="navbar-right">
        <span className="navbar-role">{roleLabels[role]}</span>
        <span className="navbar-user">
          {user?.full_name || user?.fullName || user?.email}
        </span>
        <button className="btn-logout" onClick={handleLogout}>
          <LogOut size={14} style={{ verticalAlign: 'middle', marginRight: 4 }} />
          Log Out
        </button>
      </div>
    </nav>
  );
};

export default Navbar;
