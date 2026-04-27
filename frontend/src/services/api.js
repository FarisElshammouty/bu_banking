import axios from 'axios';

const API_BASE = process.env.REACT_APP_API_URL || 'http://localhost:8000/api/v1';

// ─── In-memory access token ────────────────────────────────────────────
//
// SECURITY: the access token is held ONLY in this module-closure variable
// — never in localStorage, sessionStorage, or any other JS-readable store.
// That means a successful XSS payload can read it from memory while the
// tab is open (an unavoidable cost of running JS in the browser) but the
// token can NOT be exfiltrated and reused after the tab closes.
//
// The refresh token lives in an httpOnly Secure SameSite cookie scoped to
// /api/v1/auth/ — JavaScript can't see it at all, so silent token rotation
// works (browser auto-attaches the cookie on /auth/refresh/) without ever
// exposing the long-lived secret to the page.
let _accessToken = null;

export function setAccessToken(token) {
  _accessToken = token || null;
}

export function getAccessToken() {
  return _accessToken;
}

export function clearAccessToken() {
  _accessToken = null;
}

const api = axios.create({
  baseURL: API_BASE,
  headers: { 'Content-Type': 'application/json' },
  // CRITICAL: send the refresh cookie on every same-origin auth request.
  // Without this, the browser strips Set-Cookie's Secure cookie from
  // cross-origin XHRs and the refresh endpoint can't see it.
  withCredentials: true,
});

// Bare axios instance for the silent-refresh round-trip — using the
// shared `api` would re-enter the response interceptor on a 401 and loop.
const refreshClient = axios.create({
  baseURL: API_BASE,
  headers: { 'Content-Type': 'application/json' },
  withCredentials: true,
});

// Request interceptor — attach the in-memory access token if we have one.
api.interceptors.request.use(
  (config) => {
    if (_accessToken) {
      config.headers.Authorization = `Bearer ${_accessToken}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Capture the X-Request-ID from every response so the ErrorBoundary
// can show the most recent one to the user when something crashes.
// Stashed on `window` because render-phase exceptions can't read state.
function _rememberRequestId(response) {
  try {
    const rid = response?.headers?.['x-request-id'];
    if (rid && typeof window !== 'undefined') {
      window.__lastRequestId = rid;
    }
  } catch (_) { /* swallow */ }
  return response;
}

// ─── Single-flight refresh ────────────────────────────────────────────
//
// If 5 requests fire concurrently and all 401, we want ONE refresh call,
// not five. Cache the in-flight promise so concurrent retries piggy-back.
let _refreshInFlight = null;

function _doRefresh() {
  if (_refreshInFlight) return _refreshInFlight;
  // Empty body — the refresh token rides in the cookie.
  _refreshInFlight = refreshClient.post('/auth/refresh/', {})
    .then((res) => {
      const newAccess = res?.data?.access;
      if (!newAccess) throw new Error('Refresh response missing access token');
      setAccessToken(newAccess);
      return newAccess;
    })
    .finally(() => { _refreshInFlight = null; });
  return _refreshInFlight;
}

// Exposed so AuthContext can perform the silent refresh on app load.
export function silentRefresh() {
  return _doRefresh();
}

// Response interceptor - handle token refresh on 401.
api.interceptors.response.use(
  (response) => _rememberRequestId(response),
  async (error) => {
    _rememberRequestId(error?.response);
    const originalRequest = error.config;

    // Don't try to refresh on the refresh endpoint itself — that's the
    // signal the cookie itself is dead and we have to send the user back
    // to /login.
    const isRefreshCall = originalRequest?.url?.includes('/auth/refresh/');

    if (error.response?.status === 401 && !originalRequest._retry && !isRefreshCall) {
      originalRequest._retry = true;
      try {
        const newAccess = await _doRefresh();
        originalRequest.headers.Authorization = `Bearer ${newAccess}`;
        return api(originalRequest);
      } catch {
        // Refresh failed — wipe local state and bounce to login. We
        // intentionally don't await /auth/logout/ because the cookie
        // is already invalid; the server will accept whatever's there.
        clearAccessToken();
        try { localStorage.removeItem('user'); } catch (_) { /* noop */ }
        if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
          window.location.href = '/login';
        }
        return Promise.reject(error);
      }
    }

    return Promise.reject(error);
  }
);

// ── Auth API ──
export const authAPI = {
  login: (email, password, otp) =>
    api.post('/auth/login/', { email, password, ...(otp ? { otp } : {}) }),
  register: (data) => api.post('/auth/register/', data),
  // Logout — server reads the refresh from the cookie (or body for older
  // clients) and clears the cookie via Set-Cookie on the response.
  logout: () => api.post('/auth/logout/', {}),
  // Manual refresh — the cookie does the work; body intentionally empty.
  refresh: () => api.post('/auth/refresh/', {}),

  // Password reset (always returns 202 — never reveals account existence)
  requestPasswordReset: (email) =>
    api.post('/auth/password/reset/request/', { email }),
  confirmPasswordReset: ({ token, newPassword, newPasswordConfirm }) =>
    api.post('/auth/password/reset/confirm/', {
      token,
      new_password: newPassword,
      new_password_confirm: newPasswordConfirm,
    }),

  // Email verification (request requires auth, confirm does not)
  requestEmailVerification: () => api.post('/auth/email/verify/request/'),
  confirmEmailVerification: (token) =>
    api.post('/auth/email/verify/confirm/', { token }),
};

// ── 2FA API ──
export const twoFactorAPI = {
  status: () => api.get('/auth/2fa/status/'),
  enroll: () => api.post('/auth/2fa/enroll/'),
  verify: (code) => api.post('/auth/2fa/verify/', { code }),
  disable: (password, code) => api.post('/auth/2fa/disable/', { password, code }),
};

// ── User API ──
export const userAPI = {
  getProfile: () => api.get('/users/me/'),
  updateProfile: (data) => api.patch('/users/me/', data),
  listUsers: (params) => api.get('/users/', { params }),
};

// ── Banking API ──
export const bankingAPI = {
  getAccounts: () => api.get('/accounts/'),
  getAccount: (id) => api.get(`/accounts/${id}/`),
  createAccount: (data) => api.post('/accounts/', data),
  getTransactions: (params) => api.get('/transactions/', { params }),
  /**
   * Submit a transfer.
   *
   * Pass `idempotencyKey` (any opaque string — typically a UUID
   * generated once when the user clicks "Send") to make the request
   * safe to retry. The backend caches the response for 24h: re-sending
   * the same key + same body returns the cached transaction without
   * debiting the account again.
   */
  transfer: (data, { idempotencyKey } = {}) => api.post(
    '/transactions/transfer/', data,
    idempotencyKey ? { headers: { 'Idempotency-Key': idempotencyKey } } : {},
  ),
  deposit: (data) => api.post('/transactions/deposit/', data),
  getRoundUpBalance: (accountId) => api.get(`/accounts/${accountId}/roundups/`),
  toggleRoundUp: (accountId) => api.post(`/accounts/${accountId}/enable-roundup/`),
  reclaimRoundUp: (accountId) => api.post(`/accounts/${accountId}/reclaim-roundup/`),
  getSpendingTrends: (accountId, months) => api.get(`/accounts/${accountId}/spending-trends/`, { params: { months } }),
  getTopSpenders: () => api.get('/transactions/top-spenders/'),
  getSanctionedReport: () => api.get('/transactions/sanctioned-report/'),
  /**
   * Download transactions as a CSV file (synchronous — fine for small
   * ranges, but blocks the request thread for large ones).
   * Returns the raw Blob so callers can trigger a browser download —
   * we intentionally don't call `URL.createObjectURL` here so tests
   * can assert on the request shape without touching window APIs.
   */
  exportTransactionsCSV: (params) =>
    api.get('/transactions/export.csv', {
      params,
      responseType: 'blob',
    }),

  // ─── Async export ────────────────────────────────────────────────
  // Use the async endpoints for any export covering more than a few
  // months — the worker builds the file in the background so a slow
  // query can't tie up a request thread or hit a proxy timeout.
  // Pattern:
  //   const { data: job } = await bankingAPI.createExport({ start, end })
  //   // Poll `getExport(job.id)` until status === 'completed'
  //   const blob = await bankingAPI.downloadExport(job.id)
  createExport: (params) =>
    api.post('/transactions/exports/create/', params || {}),
  listExports: () =>
    api.get('/transactions/exports/'),
  getExport: (id) =>
    api.get(`/transactions/exports/${id}/`),
  downloadExport: (id) =>
    api.get(`/transactions/exports/${id}/download/`, { responseType: 'blob' }),
};

// ── Beneficiary API ──
export const beneficiaryAPI = {
  list: () => api.get('/beneficiaries/'),
  create: (data) => api.post('/beneficiaries/', data),
  delete: (id) => api.delete(`/beneficiaries/${id}/`),
};

// ── Audit API ──
export const auditAPI = {
  list: (params) => api.get('/audit/', { params }),
  get: (id) => api.get(`/audit/${id}/`),
};

// ── Fraud API ──
export const fraudAPI = {
  getDashboard: () => api.get('/fraud/dashboard/'),
  getRules: () => api.get('/fraud/rules/'),
  getRule: (id) => api.get(`/fraud/rules/${id}/`),
  updateRule: (id, data) => api.patch(`/fraud/rules/${id}/`, data),
  getAlerts: (params) => api.get('/fraud/alerts/', { params }),
  getAlert: (id) => api.get(`/fraud/alerts/${id}/`),
  updateAlert: (id, data) => api.patch(`/fraud/alerts/${id}/`, data),
  resolveAlert: (id, data) => api.post(`/fraud/alerts/${id}/resolve/`, data),
  approvePending: (txnId) => api.post(`/fraud/pending/${txnId}/approve/`),
  rejectPending: (txnId) => api.post(`/fraud/pending/${txnId}/reject/`),
};

// ── Business API ──
export const businessAPI = {
  list: (params) => api.get('/businesses/', { params }),
  get: (id) => api.get(`/businesses/${id}/`),
  create: (data) => api.post('/businesses/', data),
  update: (id, data) => api.patch(`/businesses/${id}/`, data),
  delete: (id) => api.delete(`/businesses/${id}/`),
};

// ── Analytics API (Phase 3) ──
export const analyticsAPI = {
  // Categories
  getCategories: () => api.get('/analytics/categories/'),
  getCategory: (id) => api.get(`/analytics/categories/${id}/`),
  createCategory: (data) => api.post('/analytics/categories/', data),
  updateCategory: (id, data) => api.patch(`/analytics/categories/${id}/`, data),
  deleteCategory: (id) => api.delete(`/analytics/categories/${id}/`),
  // Budgets
  getBudgets: (params) => api.get('/analytics/budgets/', { params }),
  getBudget: (id) => api.get(`/analytics/budgets/${id}/`),
  createBudget: (data) => api.post('/analytics/budgets/', data),
  updateBudget: (id, data) => api.patch(`/analytics/budgets/${id}/`, data),
  deleteBudget: (id) => api.delete(`/analytics/budgets/${id}/`),
  // Savings goals
  getGoals: () => api.get('/analytics/goals/'),
  getGoal: (id) => api.get(`/analytics/goals/${id}/`),
  createGoal: (data) => api.post('/analytics/goals/', data),
  updateGoal: (id, data) => api.patch(`/analytics/goals/${id}/`, data),
  deleteGoal: (id) => api.delete(`/analytics/goals/${id}/`),
  contributeGoal: (id, amount) => api.post(`/analytics/goals/${id}/contribute/`, { amount }),
  // Wellness summary
  getWellness: () => api.get('/analytics/wellness/'),
};

// ── Scheduled Payments API ──
export const scheduledPaymentAPI = {
  list: (params) => api.get('/scheduled-payments/', { params }),
  get: (id) => api.get(`/scheduled-payments/${id}/`),
  create: (data) => api.post('/scheduled-payments/', data),
  update: (id, data) => api.patch(`/scheduled-payments/${id}/`, data),
  cancel: (id) => api.delete(`/scheduled-payments/${id}/`),
  pause: (id) => api.post(`/scheduled-payments/${id}/pause/`),
  resume: (id) => api.post(`/scheduled-payments/${id}/resume/`),
};

// ── Admin API (system-health dashboard — admin role only) ──
export const adminAPI = {
  getDashboard: () => api.get('/admin/dashboard/'),
  getHealth: () => api.get('/admin/health/'),
};

// ── Notifications API ──
export const notificationAPI = {
  list: (params) => api.get('/notifications/', { params }),
  unreadCount: () => api.get('/notifications/unread-count/'),
  markRead: (id) => api.post(`/notifications/${id}/read/`),
  markAllRead: () => api.post('/notifications/mark-all-read/'),
  delete: (id) => api.delete(`/notifications/${id}/`),
};

export default api;
