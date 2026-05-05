import React, { useState, useEffect, useRef, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import { Bell, CheckCheck, X, AlertTriangle, Info, CheckCircle2, ShieldAlert } from 'lucide-react';
import { notificationAPI } from '../services/api';

const POLL_INTERVAL_MS = 30000;

const severityIcon = (sev) => {
  switch (sev) {
    case 'critical':
      return <ShieldAlert size={16} className="notif-icon notif-icon-critical" />;
    case 'warning':
      return <AlertTriangle size={16} className="notif-icon notif-icon-warning" />;
    case 'success':
      return <CheckCircle2 size={16} className="notif-icon notif-icon-success" />;
    default:
      return <Info size={16} className="notif-icon notif-icon-info" />;
  }
};

const timeAgo = (iso) => {
  if (!iso) return '';
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
};

const NotificationBell = () => {
  const [unreadCount, setUnreadCount] = useState(0);
  const [notifications, setNotifications] = useState([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  // Two separate refs because the dropdown lives in a portal at the
  // document body, while the trigger button stays inside the sidebar.
  // Click-outside detection has to consider both.
  const triggerRef = useRef(null);
  const dropdownRef = useRef(null);
  const navigate = useNavigate();

  const fetchUnread = useCallback(async () => {
    try {
      const { data } = await notificationAPI.unreadCount();
      setUnreadCount(data.unread_count || 0);
    } catch (_) {
      // silent failure
    }
  }, []);

  const fetchList = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await notificationAPI.list({ limit: 10 });
      const results = Array.isArray(data) ? data : data.results || [];
      setNotifications(results);
    } catch (_) {
      setNotifications([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchUnread();
    const interval = setInterval(fetchUnread, POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [fetchUnread]);

  useEffect(() => {
    if (open) fetchList();
  }, [open, fetchList]);

  useEffect(() => {
    const handleClickOutside = (e) => {
      const inDropdown = dropdownRef.current && dropdownRef.current.contains(e.target);
      const inTrigger = triggerRef.current && triggerRef.current.contains(e.target);
      if (!inDropdown && !inTrigger) {
        setOpen(false);
      }
    };
    if (open) document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [open]);

  const handleClickItem = async (notif) => {
    if (!notif.is_read) {
      try {
        await notificationAPI.markRead(notif.id);
        setUnreadCount((c) => Math.max(0, c - 1));
        setNotifications((list) =>
          list.map((n) => (n.id === notif.id ? { ...n, is_read: true } : n))
        );
      } catch (_) {}
    }
    setOpen(false);
    if (notif.link) navigate(notif.link);
  };

  const handleMarkAllRead = async (e) => {
    e.stopPropagation();
    try {
      await notificationAPI.markAllRead();
      setUnreadCount(0);
      setNotifications((list) => list.map((n) => ({ ...n, is_read: true })));
    } catch (_) {}
  };

  const handleDismiss = async (e, notif) => {
    e.stopPropagation();
    try {
      await notificationAPI.delete(notif.id);
      setNotifications((list) => list.filter((n) => n.id !== notif.id));
      if (!notif.is_read) setUnreadCount((c) => Math.max(0, c - 1));
    } catch (_) {}
  };

  const handleViewAll = () => {
    setOpen(false);
    navigate('/notifications');
  };

  return (
    <div className="notif-wrapper" ref={triggerRef}>
      <button
        type="button"
        className="notif-trigger"
        aria-label="Notifications"
        onClick={() => setOpen((o) => !o)}
        data-tour="notification-bell"
      >
        <Bell size={18} />
        {unreadCount > 0 && (
          <span className="notif-badge">
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>

      {/* The dropdown is rendered into a portal so it escapes the
          sidebar's overflow/contain containment. Without this it gets
          clipped to the 248px sidebar width and is invisible. */}
      {open && createPortal(
        <div className="notif-dropdown" ref={dropdownRef}>
          <div className="notif-dropdown-header">
            <span className="notif-dropdown-title">Notifications</span>
            {unreadCount > 0 && (
              <button
                type="button"
                className="notif-mark-all"
                onClick={handleMarkAllRead}
                title="Mark all as read"
              >
                <CheckCheck size={14} />
                <span>Mark all read</span>
              </button>
            )}
          </div>

          <div className="notif-list">
            {loading && <div className="notif-empty">Loading…</div>}
            {!loading && notifications.length === 0 && (
              <div className="notif-empty">You're all caught up.</div>
            )}
            {!loading &&
              notifications.map((n) => (
                <div
                  key={n.id}
                  className={`notif-item ${n.is_read ? 'read' : 'unread'}`}
                  onClick={() => handleClickItem(n)}
                >
                  {severityIcon(n.severity)}
                  <div className="notif-body">
                    <div className="notif-title">{n.title}</div>
                    <div className="notif-message">{n.message}</div>
                    <div className="notif-time">{timeAgo(n.created_at)}</div>
                  </div>
                  <button
                    type="button"
                    className="notif-dismiss"
                    onClick={(e) => handleDismiss(e, n)}
                    aria-label="Dismiss"
                  >
                    <X size={12} />
                  </button>
                </div>
              ))}
          </div>

          <div className="notif-dropdown-footer">
            <button type="button" className="notif-view-all" onClick={handleViewAll}>
              View all notifications
            </button>
          </div>
        </div>,
        document.body,
      )}
    </div>
  );
};

export default NotificationBell;
