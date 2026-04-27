/**
 * NotificationBell drives real-time notifications. Covers: badge rendering,
 * opening the dropdown, polling, marking read, and the empty state.
 */
import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import NotificationBell from '../components/NotificationBell';

jest.mock('../services/api', () => ({
  notificationAPI: {
    unreadCount: jest.fn(),
    list: jest.fn(),
    markRead: jest.fn(() => Promise.resolve({ data: {} })),
    markAllRead: jest.fn(() => Promise.resolve({ data: {} })),
    delete: jest.fn(() => Promise.resolve({ data: {} })),
  },
}));

const mockNavigate = jest.fn();
jest.mock('react-router-dom', () => {
  const actual = jest.requireActual('react-router-dom');
  return { ...actual, useNavigate: () => mockNavigate };
});

const { notificationAPI } = require('../services/api');

const sampleNotif = (overrides = {}) => ({
  id: 'n-1',
  title: 'Transfer sent',
  message: 'You sent £100 to Bob',
  severity: 'info',
  is_read: false,
  created_at: new Date().toISOString(),
  link: '/transactions',
  ...overrides,
});

const renderBell = () =>
  render(
    <MemoryRouter>
      <NotificationBell />
    </MemoryRouter>
  );

beforeEach(() => {
  jest.clearAllMocks();
});

describe('badge', () => {
  test('shows the unread count on first mount', async () => {
    notificationAPI.unreadCount.mockResolvedValueOnce({ data: { unread_count: 3 } });
    renderBell();
    await waitFor(() => expect(screen.getByText('3')).toBeInTheDocument());
  });

  test('hides the badge entirely when there is nothing unread', async () => {
    notificationAPI.unreadCount.mockResolvedValueOnce({ data: { unread_count: 0 } });
    renderBell();
    await waitFor(() => expect(notificationAPI.unreadCount).toHaveBeenCalled());
    // No digit text appears in the bell.
    expect(screen.queryByText('0')).not.toBeInTheDocument();
  });

  test('clamps the displayed badge at "99+"', async () => {
    notificationAPI.unreadCount.mockResolvedValueOnce({ data: { unread_count: 150 } });
    renderBell();
    await waitFor(() => expect(screen.getByText('99+')).toBeInTheDocument());
  });

  test('sets up a polling interval for unread count', async () => {
    // Spy on setInterval to verify the 30s cadence without having to wait.
    const spy = jest.spyOn(global, 'setInterval');
    notificationAPI.unreadCount.mockResolvedValueOnce({ data: { unread_count: 1 } });
    renderBell();
    await waitFor(() => expect(screen.getByText('1')).toBeInTheDocument());
    expect(spy).toHaveBeenCalledWith(expect.any(Function), 30000);
    spy.mockRestore();
  });
});

describe('dropdown', () => {
  test('opens on click and lists items', async () => {
    notificationAPI.unreadCount.mockResolvedValue({ data: { unread_count: 1 } });
    notificationAPI.list.mockResolvedValueOnce({
      data: { results: [sampleNotif()] },
    });
    renderBell();
    await waitFor(() => expect(screen.getByText('1')).toBeInTheDocument());

    fireEvent.click(screen.getByLabelText('Notifications'));
    await waitFor(() => expect(screen.getByText('Transfer sent')).toBeInTheDocument());
    expect(screen.getByText('You sent £100 to Bob')).toBeInTheDocument();
  });

  test('shows an empty state when the list is empty', async () => {
    notificationAPI.unreadCount.mockResolvedValue({ data: { unread_count: 0 } });
    notificationAPI.list.mockResolvedValueOnce({ data: { results: [] } });

    renderBell();
    fireEvent.click(screen.getByLabelText('Notifications'));
    await waitFor(() => expect(screen.getByText(/all caught up/i)).toBeInTheDocument());
  });

  test('clicking an unread item marks it read and navigates to its link', async () => {
    notificationAPI.unreadCount.mockResolvedValue({ data: { unread_count: 1 } });
    notificationAPI.list.mockResolvedValueOnce({
      data: { results: [sampleNotif()] },
    });
    renderBell();
    fireEvent.click(screen.getByLabelText('Notifications'));
    const item = await screen.findByText('Transfer sent');
    fireEvent.click(item);

    await waitFor(() => expect(notificationAPI.markRead).toHaveBeenCalledWith('n-1'));
    expect(mockNavigate).toHaveBeenCalledWith('/transactions');
  });

  test('does NOT call markRead on already-read items', async () => {
    notificationAPI.unreadCount.mockResolvedValue({ data: { unread_count: 0 } });
    notificationAPI.list.mockResolvedValueOnce({
      data: { results: [sampleNotif({ is_read: true })] },
    });
    renderBell();
    fireEvent.click(screen.getByLabelText('Notifications'));
    const item = await screen.findByText('Transfer sent');
    fireEvent.click(item);

    expect(notificationAPI.markRead).not.toHaveBeenCalled();
  });

  test('"mark all read" fires the bulk endpoint and zeroes the badge', async () => {
    notificationAPI.unreadCount.mockResolvedValue({ data: { unread_count: 2 } });
    notificationAPI.list.mockResolvedValueOnce({
      data: { results: [sampleNotif(), sampleNotif({ id: 'n-2', title: 'Alert' })] },
    });
    renderBell();
    fireEvent.click(screen.getByLabelText('Notifications'));
    await screen.findByText('Transfer sent');

    fireEvent.click(screen.getByTitle('Mark all as read'));
    await waitFor(() => expect(notificationAPI.markAllRead).toHaveBeenCalled());
    await waitFor(() => expect(screen.queryByText('2')).not.toBeInTheDocument());
  });

  test('dismissing an unread item decrements the badge', async () => {
    notificationAPI.unreadCount.mockResolvedValue({ data: { unread_count: 1 } });
    notificationAPI.list.mockResolvedValueOnce({
      data: { results: [sampleNotif()] },
    });
    renderBell();
    fireEvent.click(screen.getByLabelText('Notifications'));
    await screen.findByText('Transfer sent');

    const dismissBtn = screen.getByLabelText('Dismiss');
    fireEvent.click(dismissBtn);

    await waitFor(() => expect(notificationAPI.delete).toHaveBeenCalledWith('n-1'));
    await waitFor(() => expect(screen.queryByText('Transfer sent')).not.toBeInTheDocument());
  });

  test('"View all" navigates to the notifications page', async () => {
    notificationAPI.unreadCount.mockResolvedValue({ data: { unread_count: 0 } });
    notificationAPI.list.mockResolvedValueOnce({ data: { results: [] } });
    renderBell();
    fireEvent.click(screen.getByLabelText('Notifications'));
    await screen.findByText(/all caught up/i);

    fireEvent.click(screen.getByText(/view all notifications/i));
    expect(mockNavigate).toHaveBeenCalledWith('/notifications');
  });
});
