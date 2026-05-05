import React, { useState, useEffect, useRef, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import {
  LayoutDashboard, CreditCard, Send, History, ShieldAlert, Bell, Settings,
  Clock, Building2, BarChart3, FileWarning, Heart, Wallet, Target,
  ShieldCheck, CalendarClock, Activity, Search, CornerDownLeft, LogOut,
  Wifi,
} from 'lucide-react';

/**
 * CommandPalette — Cmd+K / Ctrl+K global launcher. Fuzzy-matches across
 * every route the current user has access to, plus a small set of
 * "actions" (log out, toggle sidebar). Keyboard-first: ↑/↓ moves
 * selection, Enter fires, Esc closes.
 */

const ALL_COMMANDS = [
  // Customer
  { id: 'dashboard',   label: 'Dashboard',         path: '/dashboard',   icon: LayoutDashboard, roles: ['customer', 'teller', 'compliance', 'admin'], hint: 'Home' },
  { id: 'accounts',    label: 'Accounts',          path: '/accounts',    icon: CreditCard,      roles: ['customer', 'teller', 'compliance', 'admin'] },
  { id: 'transfer',    label: 'Send Money',        path: '/transfer',    icon: Send,            roles: ['customer', 'teller', 'compliance', 'admin'], hint: 'Transfer' },
  { id: 'history',     label: 'Transaction History', path: '/transactions', icon: History,       roles: ['customer', 'teller', 'compliance', 'admin'] },
  { id: 'scheduled',   label: 'Scheduled Payments', path: '/scheduled-payments', icon: CalendarClock, roles: ['customer', 'teller', 'compliance', 'admin'] },
  // Wellness
  { id: 'wellness',    label: 'Financial Wellness', path: '/wellness',   icon: Heart,           roles: ['customer'] },
  { id: 'budgets',     label: 'Budgets',           path: '/budgets',     icon: Wallet,          roles: ['customer'] },
  { id: 'goals',       label: 'Savings Goals',     path: '/goals',       icon: Target,          roles: ['customer'] },
  { id: 'my-cards',    label: 'My Cards (NFC)',    path: '/my-cards',    icon: Wifi,            roles: ['customer'], hint: 'Cards' },
  // Security / settings
  { id: 'security',    label: 'Security Settings', path: '/settings/security', icon: ShieldCheck, roles: ['customer', 'teller', 'compliance', 'admin'] },
  { id: 'notifications', label: 'Notifications',   path: '/notifications', icon: Bell,          roles: ['customer', 'teller', 'compliance', 'admin'] },
  // Staff
  { id: 'businesses',  label: 'Businesses',        path: '/businesses',  icon: Building2,       roles: ['teller', 'compliance', 'admin'] },
  // Fraud
  { id: 'fraud',       label: 'Fraud Overview',    path: '/fraud',       icon: ShieldAlert,     roles: ['compliance', 'admin'] },
  { id: 'fraud-alerts', label: 'Fraud Alerts',     path: '/fraud/alerts', icon: Bell,           roles: ['compliance', 'admin'] },
  { id: 'fraud-rules', label: 'Fraud Rules',       path: '/fraud/rules', icon: Settings,        roles: ['compliance', 'admin'] },
  { id: 'fraud-pending', label: 'Pending Reviews', path: '/fraud/pending', icon: Clock,         roles: ['compliance', 'admin'] },
  // Admin
  { id: 'admin',       label: 'System Health',     path: '/admin',       icon: Activity,        roles: ['admin'] },
  { id: 'payment-cards', label: 'NFC Payment Cards', path: '/payment-cards', icon: Wifi,        roles: ['admin'], hint: 'Cards' },
  { id: 'top-spenders', label: 'Top Spenders',     path: '/reports/top-spenders', icon: BarChart3, roles: ['admin'] },
  { id: 'sanctioned',  label: 'Sanctioned Report', path: '/reports/sanctioned', icon: FileWarning, roles: ['admin'] },
];

// Simple subsequence fuzzy match — characters of query appear in order
// in the target. Scores by how tightly they cluster. Works well for a
// small catalogue like ours.
function fuzzyScore(query, target) {
  const q = query.toLowerCase();
  const t = target.toLowerCase();
  if (!q) return 0;
  if (t.includes(q)) return 100 - t.indexOf(q); // big boost for prefix/substring

  let qi = 0;
  let score = 0;
  let lastHit = -1;
  for (let i = 0; i < t.length && qi < q.length; i += 1) {
    if (t[i] === q[qi]) {
      score += (lastHit === i - 1) ? 4 : 1; // reward adjacent matches
      lastHit = i;
      qi += 1;
    }
  }
  if (qi < q.length) return -1; // didn't consume the whole query
  return score;
}

const CommandPalette = ({ open, onClose }) => {
  const { role, logout } = useAuth();
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const [selectedIdx, setSelectedIdx] = useState(0);
  const inputRef = useRef(null);
  const listRef = useRef(null);

  // Reset state whenever the palette reopens.
  useEffect(() => {
    if (open) {
      setQuery('');
      setSelectedIdx(0);
      // Next tick so the input is in the DOM.
      setTimeout(() => inputRef.current?.focus(), 10);
    }
  }, [open]);

  const commands = useMemo(() => {
    const pool = ALL_COMMANDS.filter((c) => !c.roles || c.roles.includes(role));
    // Synthetic actions — live in the palette but aren't routes.
    const actions = [
      { id: 'logout', label: 'Log Out', icon: LogOut, action: async () => {
        await logout(); navigate('/login');
      }, hint: 'Action' },
    ];
    const all = [...pool, ...actions];
    if (!query.trim()) return all;
    return all
      .map((c) => ({ ...c, _score: fuzzyScore(query, c.label) }))
      .filter((c) => c._score >= 0)
      .sort((a, b) => b._score - a._score);
  }, [query, role, logout, navigate]);

  // Clamp the selection pointer to the current result set.
  useEffect(() => {
    if (selectedIdx >= commands.length) setSelectedIdx(0);
  }, [commands.length, selectedIdx]);

  // Keep the highlighted item scrolled into view.
  useEffect(() => {
    if (!listRef.current) return;
    const selected = listRef.current.querySelector('.cp-item.is-active');
    if (selected) selected.scrollIntoView({ block: 'nearest' });
  }, [selectedIdx, commands.length]);

  const run = (cmd) => {
    onClose();
    if (cmd?.action) {
      cmd.action();
    } else if (cmd?.path) {
      navigate(cmd.path);
    }
  };

  const handleKey = (e) => {
    if (e.key === 'Escape') { e.preventDefault(); onClose(); return; }
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setSelectedIdx((i) => Math.min(commands.length - 1, i + 1));
      return;
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      setSelectedIdx((i) => Math.max(0, i - 1));
      return;
    }
    if (e.key === 'Enter') {
      e.preventDefault();
      run(commands[selectedIdx]);
    }
  };

  if (!open) return null;

  return (
    <div
      className="cp-overlay"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
    >
      <div
        className="cp-card"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="cp-search">
          <Search size={16} aria-hidden="true" />
          <input
            ref={inputRef}
            className="cp-input"
            value={query}
            onChange={(e) => { setQuery(e.target.value); setSelectedIdx(0); }}
            onKeyDown={handleKey}
            placeholder="Search pages, jump anywhere…"
            aria-label="Search commands"
          />
          <kbd className="cp-esc">ESC</kbd>
        </div>

        <div className="cp-list" ref={listRef} role="listbox">
          {commands.length === 0 && (
            <div className="cp-empty">No matches. Try another word.</div>
          )}
          {commands.map((cmd, i) => (
            <button
              type="button"
              key={cmd.id}
              className={`cp-item ${i === selectedIdx ? 'is-active' : ''}`}
              onClick={() => run(cmd)}
              onMouseEnter={() => setSelectedIdx(i)}
              role="option"
              aria-selected={i === selectedIdx}
            >
              <span className="cp-item-icon"><cmd.icon size={15} /></span>
              <span className="cp-item-label">{cmd.label}</span>
              {cmd.hint && <span className="cp-item-hint">{cmd.hint}</span>}
              {i === selectedIdx && (
                <span className="cp-item-kbd"><CornerDownLeft size={11} /></span>
              )}
            </button>
          ))}
        </div>

        <div className="cp-footer">
          <span><kbd>↑</kbd><kbd>↓</kbd> navigate</span>
          <span><kbd>↵</kbd> select</span>
          <span><kbd>esc</kbd> close</span>
        </div>
      </div>
    </div>
  );
};

export default CommandPalette;
