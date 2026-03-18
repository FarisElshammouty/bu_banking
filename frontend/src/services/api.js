import axios from 'axios';

const API_BASE = process.env.REACT_APP_API_URL || 'http://localhost:8000/api/v1';

const api = axios.create({
  baseURL: API_BASE,
  headers: { 'Content-Type': 'application/json' },
});

// Request interceptor - attach access token
api.interceptors.request.use(
  (config) => {
    const tokens = JSON.parse(localStorage.getItem('tokens') || '{}');
    if (tokens.access) {
      config.headers.Authorization = `Bearer ${tokens.access}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor - handle token refresh on 401
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;

      try {
        const tokens = JSON.parse(localStorage.getItem('tokens') || '{}');
        if (!tokens.refresh) throw new Error('No refresh token');

        const { data } = await axios.post(`${API_BASE}/auth/refresh/`, {
          refresh: tokens.refresh,
        });

        const newTokens = { ...tokens, access: data.access };
        if (data.refresh) newTokens.refresh = data.refresh;
        localStorage.setItem('tokens', JSON.stringify(newTokens));

        originalRequest.headers.Authorization = `Bearer ${data.access}`;
        return api(originalRequest);
      } catch {
        localStorage.removeItem('tokens');
        localStorage.removeItem('user');
        window.location.href = '/login';
        return Promise.reject(error);
      }
    }

    return Promise.reject(error);
  }
);

// ── Auth API ──
export const authAPI = {
  login: (email, password) => api.post('/auth/login/', { email, password }),
  register: (data) => api.post('/auth/register/', data),
  logout: (refresh) => api.post('/auth/logout/', { refresh }),
  refresh: (refresh) => api.post('/auth/refresh/', { refresh }),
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
  transfer: (data) => api.post('/transactions/transfer/', data),
  deposit: (data) => api.post('/transactions/deposit/', data),
  getRoundUpBalance: (accountId) => api.get(`/accounts/${accountId}/roundups/`),
  toggleRoundUp: (accountId) => api.post(`/accounts/${accountId}/enable-roundup/`),
  reclaimRoundUp: (accountId) => api.post(`/accounts/${accountId}/reclaim-roundup/`),
  getSpendingTrends: (accountId, months) => api.get(`/accounts/${accountId}/spending-trends/`, { params: { months } }),
  getTopSpenders: () => api.get('/transactions/top-spenders/'),
  getSanctionedReport: () => api.get('/transactions/sanctioned-report/'),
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

export default api;
