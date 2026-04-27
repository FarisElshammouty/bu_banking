/**
 * AuthContext — the single source of truth for login/logout/role on the
 * frontend. These tests cover the happy path, the 2FA challenge flow,
 * the register flow, role booleans, and the in-memory access token +
 * silent-refresh bootstrap.
 *
 * NOTE: as of the httpOnly refresh-cookie migration:
 *   - The access token lives in a module-closure variable in api.js
 *     (asserted via the `setAccessToken` spy).
 *   - The refresh token lives in an httpOnly cookie that JS can't see.
 *   - localStorage only holds a NON-SENSITIVE user-profile marker.
 */
import React from 'react';
import { render, screen, act } from '@testing-library/react';
import { AuthProvider, useAuth } from '../context/AuthContext';

// ── Mocks ────────────────────────────────────────────────────────────────
// jwt-decode is ESM-only in v4; mock it so Jest doesn't have to transform it.
jest.mock('jwt-decode', () => ({
  jwtDecode: jest.fn(),
}));

jest.mock('../services/api', () => ({
  authAPI: {
    login: jest.fn(),
    register: jest.fn(),
    logout: jest.fn(() => Promise.resolve({ data: {} })),
    refresh: jest.fn(),
  },
  userAPI: {
    getProfile: jest.fn(() => Promise.resolve({ data: {} })),
  },
  setAccessToken: jest.fn(),
  clearAccessToken: jest.fn(),
  silentRefresh: jest.fn(() => Promise.reject(new Error('no session'))),
}));

const { jwtDecode } = require('jwt-decode');
const {
  authAPI, userAPI, setAccessToken, clearAccessToken, silentRefresh,
} = require('../services/api');

// Harness component that exposes the whole context via a ref.
const CtxHarness = React.forwardRef((_, ref) => {
  const ctx = useAuth();
  React.useImperativeHandle(ref, () => ctx, [ctx]);
  return (
    <div>
      <span data-testid="email">{ctx.user?.email || ''}</span>
      <span data-testid="role">{ctx.role || ''}</span>
      <span data-testid="isCustomer">{String(ctx.isCustomer)}</span>
      <span data-testid="isAdmin">{String(ctx.isAdmin)}</span>
      <span data-testid="isStaff">{String(ctx.isStaff)}</span>
      <span data-testid="authed">{String(ctx.isAuthenticated)}</span>
    </div>
  );
});

const renderWithAuth = () => {
  const ref = React.createRef();
  const utils = render(
    <AuthProvider>
      <CtxHarness ref={ref} />
    </AuthProvider>
  );
  return { ...utils, ref };
};

beforeEach(() => {
  localStorage.clear();
  jest.clearAllMocks();
  // Default: no prior session — silent refresh fails closed.
  silentRefresh.mockReset();
  silentRefresh.mockRejectedValue(new Error('no session'));
});

describe('login', () => {
  test('stores access in memory + persists user, decodes role, exposes booleans', async () => {
    authAPI.login.mockResolvedValueOnce({ data: { access: 'a.b.c', refresh: 'r.t.k' } });
    jwtDecode.mockReturnValueOnce({
      email: 'alice@example.com',
      role: 'customer',
      full_name: 'Alice Customer',
    });
    userAPI.getProfile.mockResolvedValueOnce({
      data: { phone_number: '+441234567890' },
    });

    const { ref } = renderWithAuth();
    await act(async () => {
      await ref.current.login('alice@example.com', 'pw');
    });

    // Access token went to in-memory store, never to localStorage.
    expect(setAccessToken).toHaveBeenCalledWith('a.b.c');
    expect(localStorage.getItem('tokens')).toBeNull();

    const persistedUser = JSON.parse(localStorage.getItem('user'));
    expect(persistedUser.email).toBe('alice@example.com');
    expect(persistedUser.role).toBe('customer');
    expect(persistedUser.phone_number).toBe('+441234567890');

    expect(screen.getByTestId('email')).toHaveTextContent('alice@example.com');
    expect(screen.getByTestId('role')).toHaveTextContent('customer');
    expect(screen.getByTestId('isCustomer')).toHaveTextContent('true');
    expect(screen.getByTestId('isAdmin')).toHaveTextContent('false');
    expect(screen.getByTestId('isStaff')).toHaveTextContent('false');
    expect(screen.getByTestId('authed')).toHaveTextContent('true');
  });

  test('raises a flagged otpRequired error when server asks for 2FA', async () => {
    authAPI.login.mockRejectedValueOnce({
      response: { data: { otp_required: true, detail: '2FA required' } },
    });

    const { ref } = renderWithAuth();
    let caught;
    await act(async () => {
      try {
        await ref.current.login('alice@example.com', 'pw');
      } catch (err) {
        caught = err;
      }
    });
    expect(caught).toBeDefined();
    expect(caught.otpRequired).toBe(true);
    // Global error should NOT be set — the UI drives its own 2-step flow.
    expect(ref.current.error).toBeNull();
    // Access token should not have been stashed.
    expect(setAccessToken).not.toHaveBeenCalled();
  });

  test('surfaces "Invalid two-factor code" when otp field rejected', async () => {
    authAPI.login.mockRejectedValueOnce({
      response: { data: { otp: ['bad code'] } },
    });

    const { ref } = renderWithAuth();
    let caught;
    await act(async () => {
      try {
        await ref.current.login('alice@example.com', 'pw', '000000');
      } catch (err) {
        caught = err;
      }
    });
    expect(caught.otpRequired).toBe(true);
    expect(caught.message).toMatch(/invalid/i);
  });

  test('surfaces a generic error on bad credentials', async () => {
    authAPI.login.mockRejectedValueOnce({
      response: { data: { detail: 'Invalid credentials' } },
    });

    const { ref } = renderWithAuth();
    let caught;
    await act(async () => {
      try {
        await ref.current.login('a@b.c', 'wrong');
      } catch (err) {
        caught = err;
      }
    });
    expect(caught.message).toBe('Invalid credentials');
    expect(ref.current.error).toBe('Invalid credentials');
  });

  test('falls back to a default message when server returns no detail', async () => {
    authAPI.login.mockRejectedValueOnce({ response: { data: {} } });

    const { ref } = renderWithAuth();
    let caught;
    await act(async () => {
      try {
        await ref.current.login('a@b.c', 'wrong');
      } catch (err) {
        caught = err;
      }
    });
    expect(caught.message).toMatch(/login failed/i);
  });
});

describe('register', () => {
  test('stashes access in memory + persists user from the register response', async () => {
    authAPI.register.mockResolvedValueOnce({
      data: {
        tokens: { access: 'a', refresh: 'r' },
        user: { email: 'new@x.com', role: 'customer' },
      },
    });

    const { ref } = renderWithAuth();
    await act(async () => {
      await ref.current.register({ email: 'new@x.com', password: 'pw' });
    });

    expect(setAccessToken).toHaveBeenCalledWith('a');
    expect(localStorage.getItem('tokens')).toBeNull();
    expect(JSON.parse(localStorage.getItem('user')).email).toBe('new@x.com');
    expect(ref.current.user.email).toBe('new@x.com');
  });

  test('flattens field-level validation errors into a single message', async () => {
    authAPI.register.mockRejectedValueOnce({
      response: { data: { email: ['already exists'], password: ['too short'] } },
    });

    const { ref } = renderWithAuth();
    let caught;
    await act(async () => {
      try {
        await ref.current.register({ email: 'bad', password: 'x' });
      } catch (err) {
        caught = err;
      }
    });
    expect(caught.message).toMatch(/already exists/);
    expect(caught.message).toMatch(/too short/);
  });
});

describe('logout', () => {
  test('clears in-memory token + localStorage even if server call fails', async () => {
    // Pre-seed the user marker so the bootstrap effect runs and silent-refresh
    // gets a chance to fire (we let it fail, which leaves things clean).
    localStorage.setItem('user', JSON.stringify({ email: 'alice@example.com', role: 'customer' }));
    silentRefresh.mockResolvedValueOnce('refreshed-access');
    authAPI.logout.mockRejectedValueOnce(new Error('network'));

    const { ref } = renderWithAuth();
    // The provider should rehydrate from the marker pre-bootstrap.
    expect(ref.current.user.email).toBe('alice@example.com');

    await act(async () => {
      await ref.current.logout();
    });

    expect(authAPI.logout).toHaveBeenCalled();
    expect(clearAccessToken).toHaveBeenCalled();
    expect(localStorage.getItem('user')).toBeNull();
    expect(ref.current.user).toBeNull();
    expect(ref.current.isAuthenticated).toBe(false);
  });

  test('still calls server logout even with no local user — cookie may still exist', async () => {
    const { ref } = renderWithAuth();
    await act(async () => {
      await ref.current.logout();
    });
    // We always hit the endpoint so the server can clear the cookie + blacklist.
    expect(authAPI.logout).toHaveBeenCalled();
  });
});

describe('silent refresh on bootstrap', () => {
  test('attempts a refresh when a stored user marker is present', async () => {
    localStorage.setItem('user', JSON.stringify({ email: 'persisted@x.com', role: 'customer' }));
    silentRefresh.mockResolvedValueOnce('new-access');
    userAPI.getProfile.mockResolvedValueOnce({
      data: { email: 'persisted@x.com', role: 'customer', full_name: 'P' },
    });

    let ref;
    await act(async () => {
      ref = renderWithAuth().ref;
    });
    expect(silentRefresh).toHaveBeenCalled();
    expect(ref.current.isAuthenticated).toBe(true);
  });

  test('clears state when refresh fails', async () => {
    localStorage.setItem('user', JSON.stringify({ email: 'expired@x.com', role: 'customer' }));
    silentRefresh.mockRejectedValueOnce(new Error('expired cookie'));

    let ref;
    await act(async () => {
      ref = renderWithAuth().ref;
    });
    expect(silentRefresh).toHaveBeenCalled();
    expect(clearAccessToken).toHaveBeenCalled();
    expect(localStorage.getItem('user')).toBeNull();
    expect(ref.current.user).toBeNull();
  });

  test('skips refresh when no user marker exists', async () => {
    let ref;
    await act(async () => {
      ref = renderWithAuth().ref;
    });
    expect(silentRefresh).not.toHaveBeenCalled();
    expect(ref.current.user).toBeNull();
  });
});

describe('role helpers', () => {
  test.each([
    ['customer', { isCustomer: true, isStaff: false, isAdmin: false }],
    ['teller', { isCustomer: false, isStaff: true, isAdmin: false }],
    ['compliance', { isCustomer: false, isStaff: true, isAdmin: false }],
    ['admin', { isCustomer: false, isStaff: true, isAdmin: true }],
  ])('role=%s sets the correct booleans', (role, expected) => {
    localStorage.setItem('user', JSON.stringify({ email: 'x@y.z', role }));
    const { ref } = renderWithAuth();
    expect(ref.current.isCustomer).toBe(expected.isCustomer);
    expect(ref.current.isStaff).toBe(expected.isStaff);
    expect(ref.current.isAdmin).toBe(expected.isAdmin);
  });
});
