import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { Bell, CheckCheck, Trash2, AlertTriangle, Info, CheckCircle2, ShieldAlert } from 'lucide-react';
import { notificationAPI } from '../services/api';
import { SkeletonDashboard } from '../components/LoadingSkeleton';

const severityIcon = (sev) => {
  const size = 18;
  switch (sev) {
    case 'critical': return <ShieldAlert size={size} className="notif-icon notif-icon-critical" />;
    case 'warning': return <AlertTriangle size={size} className="notif-icon notif-icon-warning" />;
    case 'success': return <CheckCircle2 size={size} className="notif-icon notif-icon-success" />;
    default: return <Info size={size} className="notif-icon notif-icon-info" />;
  }
};

const formatDate = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return d.toLocaleString('en-GB', {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
};

const NotificationsPage = () => {
  const [notifications, setNotifications] = useState([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState('all'); // all | unread | critical
  const navigate = useNavigate();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      if (filter === 'unread') params.is_read = 'false';
      if (filter === 'critical') params.severity = 'critical';
      const { data } = await notificationAPI.list(params);
      const results = Array.isArray(data) ? data : data.results || [];
      setNotifications(results);
    } catch (_) {
      setNotifications([]);
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    load();
  }, [load]);

  const handleMarkRead = async (n) => {
    if (n.is_read) return;
    try {
      await notificationAPI.markRead(n.id);
      setNotifications((list) =>
        list.map((x) => (x.id === n.id ? { ...x, is_read: true } : x))
      );
    } catch (_) {}
  };

  const handleMarkAllRead = async () => {
    try {
      await notificationAPI.markAllRead();
      setNotifications((list) => list.map((x) => ({ ...x, is_read: true })));
    } catch (_) {}
  };

  const handleDelete = async (n) => {
    try {
      await notificationAPI.delete(n.id);
      setNotifications((list) => list.filter((x) => x.id !== n.id));
    } catch (_) {}
  };

  const handleClick = async (n) => {
    await handleMarkRead(n);
    if (n.link) navigate(n.link);
  };

  if (loading) return <SkeletonDashboard />;

  return (
    <div className="page-container">
      <div className="page-header">
        <div>
          <h1><Bell size={22} style={{ verticalAlign: 'middle', marginRight: 8 }} />Notifications</h1>
          <p className="page-subtitle">Transfer confirmations, fraud alerts, goal milestones and more.</p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select
            className="form-input"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            style={{ minWidth: 140 }}
          >
            <option value="all">All</option>
            <option value="unread">Unread only</option>
            <option value="critical">Critical only</option>
          </select>
          <button type="button" className="btn btn-secondary" onClick={handleMarkAllRead}>
            <CheckCheck size={14} style={{ verticalAlign: 'middle', marginRight: 4 }} />
            Mark all read
          </button>
        </div>
      </div>

      <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
        {notifications.length === 0 ? (
          <div className="notif-empty" style={{ padding: '48px 16px' }}>
            No notifications to show.
          </div>
        ) : (
          notifications.map((n) => (
            <div
              key={n.id}
              className={`notif-item ${n.is_read ? 'read' : 'unread'}`}
              style={{ padding: '16px 20px' }}
              onClick={() => handleClick(n)}
            >
              {severityIcon(n.severity)}
              <div className="notif-body">
                <div className="notif-title" style={{ fontSize: 14 }}>{n.title}</div>
                <div className="notif-message" style={{ fontSize: 13, WebkitLineClamp: 'unset' }}>{n.message}</div>
                <div className="notif-time">{formatDate(n.created_at)}</div>
              </div>
              <button
                type="button"
                className="notif-dismiss"
                style={{ opacity: 1 }}
                onClick={(e) => { e.stopPropagation(); handleDelete(n); }}
                aria-label="Delete"
              >
                <Trash2 size={14} />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
};

export default NotificationsPage;
