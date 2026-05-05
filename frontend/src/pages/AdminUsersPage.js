import React, { useState, useEffect, useMemo, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { userAPI } from '../services/api';
import {
  Users, Search, Settings as SettingsIcon, ShieldCheck, ShieldAlert,
  CheckCircle2, XCircle, Mail, ChevronRight, KeyRound,
} from 'lucide-react';
import { formatGBP } from '../utils/money';

/**
 * AdminUsersPage — searchable, filterable list of every user on the
 * platform. Acts as the entry point for the "Manage Account" workflow.
 *
 * Each row links into AdminUserDetailPage where the admin can edit the
 * profile, reset the password, force-logout, disable 2FA, or delete
 * the account.
 *
 * Filters are kept on the client (the dataset is small — full bank
 * has ≪1000 users) so chips toggle instantly without round-trips.
 */
const ROLES = [
  { key: 'all', label: 'All' },
  { key: 'customer', label: 'Customers' },
  { key: 'teller', label: 'Tellers' },
  { key: 'compliance', label: 'Compliance' },
  { key: 'admin', label: 'Admins' },
];

const ROLE_BADGE = {
  admin: 'danger',
  compliance: 'warning',
  teller: 'info',
  customer: 'success',
};

const formatDate = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  const now = Date.now();
  const diffMs = now - d.getTime();
  if (diffMs < 60_000) return 'just now';
  if (diffMs < 3_600_000) return `${Math.floor(diffMs / 60_000)}m ago`;
  if (diffMs < 86_400_000) return `${Math.floor(diffMs / 3_600_000)}h ago`;
  if (diffMs < 7 * 86_400_000) return `${Math.floor(diffMs / 86_400_000)}d ago`;
  return d.toLocaleDateString();
};

const AdminUsersPage = () => {
  const navigate = useNavigate();
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [filter, setFilter] = useState('');
  const [roleFilter, setRoleFilter] = useState('all');
  const [showInactive, setShowInactive] = useState(true);

  const fetchUsers = useCallback(async () => {
    try {
      const { data } = await userAPI.listUsers({ page_size: 200 });
      const list = data.results || data;
      setUsers(Array.isArray(list) ? list : []);
      setError('');
    } catch (err) {
      console.error('User list fetch failed:', err);
      setError(err.response?.data?.detail || 'Failed to load users.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchUsers(); }, [fetchUsers]);

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return users.filter((u) => {
      if (roleFilter !== 'all' && u.role !== roleFilter) return false;
      if (!showInactive && !u.is_active) return false;
      if (!q) return true;
      return (
        u.email?.toLowerCase().includes(q) ||
        u.full_name?.toLowerCase().includes(q) ||
        u.first_name?.toLowerCase().includes(q) ||
        u.last_name?.toLowerCase().includes(q) ||
        u.username?.toLowerCase().includes(q)
      );
    });
  }, [users, filter, roleFilter, showInactive]);

  const roleCounts = useMemo(() => {
    const counts = { all: users.length };
    users.forEach((u) => { counts[u.role] = (counts[u.role] || 0) + 1; });
    return counts;
  }, [users]);

  return (
    <div className="page-enter">
      <div className="page-header">
        <h1><Users size={24} /> Manage Users</h1>
        <div style={{ color: 'var(--text-muted)', fontSize: 13 }}>
          {filtered.length} of {users.length} users
        </div>
      </div>

      {error && <div className="alert alert-danger" style={{ marginBottom: 14 }}>{error}</div>}

      {/* Role chips */}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
        {ROLES.map((r) => (
          <button
            key={r.key}
            onClick={() => setRoleFilter(r.key)}
            className="btn"
            style={{
              padding: '6px 12px', fontSize: 12,
              border: '1px solid',
              borderColor: roleFilter === r.key ? 'var(--accent-cyan)' : 'var(--glass-border)',
              background: roleFilter === r.key ? 'rgba(0, 212, 255, 0.1)' : 'transparent',
              color: roleFilter === r.key ? 'var(--accent-cyan)' : 'var(--text-secondary)',
            }}
          >
            {r.label}
            <span style={{ marginLeft: 6, opacity: 0.7 }}>
              {roleCounts[r.key] || 0}
            </span>
          </button>
        ))}
        <label
          style={{
            display: 'inline-flex', alignItems: 'center', gap: 6,
            fontSize: 12, color: 'var(--text-muted)', marginLeft: 'auto',
            cursor: 'pointer',
          }}
        >
          <input
            type="checkbox"
            checked={showInactive}
            onChange={(e) => setShowInactive(e.target.checked)}
          />
          Show inactive
        </label>
      </div>

      {/* Search */}
      <div className="card" style={{ padding: '10px 14px', marginBottom: 18 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <Search size={16} style={{ color: 'var(--text-muted)' }} />
          <input
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Search by name, email, or username…"
            style={{
              flex: 1, background: 'transparent', border: 'none',
              color: 'var(--text-primary)', fontSize: 14, outline: 'none',
            }}
          />
          {filter && (
            <button
              className="btn btn-secondary"
              onClick={() => setFilter('')}
              style={{ padding: '4px 10px', fontSize: 12 }}
            >
              Clear
            </button>
          )}
        </div>
      </div>

      {loading ? (
        <div className="card empty-state"><p>Loading…</p></div>
      ) : filtered.length === 0 ? (
        <div className="card empty-state">
          <p>{filter || roleFilter !== 'all' ? 'No users match the current filters.' : 'No users found.'}</p>
        </div>
      ) : (
        <div className="glass-card" style={{ padding: 0, overflow: 'hidden' }}>
          <table className="table" style={{ marginBottom: 0 }}>
            <thead>
              <tr>
                <th>User</th>
                <th>Role</th>
                <th>Status</th>
                <th style={{ textAlign: 'right' }}>Accounts</th>
                <th style={{ textAlign: 'right' }}>Balance</th>
                <th>Last login</th>
                <th style={{ width: 60 }}></th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((u) => (
                <tr
                  key={u.id}
                  onClick={() => navigate(`/admin/users/${u.id}`)}
                  style={{ cursor: 'pointer' }}
                >
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                      <span
                        style={{
                          width: 32, height: 32, borderRadius: '50%',
                          background: u.is_active ? 'var(--grad-brand)' : 'rgba(255,255,255,0.1)',
                          color: u.is_active ? '#0f172a' : 'var(--text-muted)',
                          display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                          fontWeight: 700, fontSize: 12, flexShrink: 0,
                        }}
                      >
                        {(u.full_name || u.email).split(' ').slice(0, 2).map((p) => p[0]?.toUpperCase() || '').join('') || '?'}
                      </span>
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontSize: 13.5, fontWeight: 600, color: 'var(--text-primary)' }}>
                          {u.full_name || '—'}
                        </div>
                        <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                          {u.email}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td>
                    <span
                      className={`badge badge-${ROLE_BADGE[u.role] || 'info'}`}
                      style={{ fontSize: 10, textTransform: 'uppercase', letterSpacing: 0.5 }}
                    >
                      {u.role_display || u.role}
                    </span>
                  </td>
                  <td>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 3, fontSize: 11 }}>
                      <span style={{ color: u.is_active ? 'var(--accent-green)' : 'var(--accent-red)', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                        {u.is_active ? <CheckCircle2 size={12} /> : <XCircle size={12} />}
                        {u.is_active ? 'Active' : 'Disabled'}
                      </span>
                      <span style={{ color: u.is_verified ? 'var(--text-muted)' : 'var(--accent-orange)', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                        <Mail size={11} /> {u.is_verified ? 'Verified' : 'Unverified'}
                      </span>
                      {u.totp_enabled && (
                        <span style={{ color: 'var(--accent-cyan)', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                          <ShieldCheck size={11} /> 2FA
                        </span>
                      )}
                    </div>
                  </td>
                  <td style={{ textAlign: 'right' }} className="num">
                    {u.bank_accounts_count ?? 0}
                  </td>
                  <td style={{ textAlign: 'right' }} className="num">
                    {formatGBP(u.total_balance || 0)}
                  </td>
                  <td style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                    {formatDate(u.last_login)}
                  </td>
                  <td style={{ textAlign: 'right' }}>
                    <ChevronRight size={16} style={{ color: 'var(--text-muted)' }} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

export default AdminUsersPage;
