/**
 * Unit tests for the API layer.
 *
 * The goal is to pin down the URL shapes, HTTP verbs, and payload
 * massaging that each API function does. If someone accidentally changes
 * `/transactions/transfer/` to `/transactions/transfers/`, mutation testing
 * will catch it, and so will these tests.
 */
import axios from 'axios';

// Mock axios.create to return a rich mock instance we can assert against,
// and axios.post itself for the refresh fallback path.
jest.mock('axios', () => {
  const requestHandlers = { request: [], response: [] };
  const instance = {
    get: jest.fn(() => Promise.resolve({ data: {} })),
    post: jest.fn(() => Promise.resolve({ data: {} })),
    patch: jest.fn(() => Promise.resolve({ data: {} })),
    delete: jest.fn(() => Promise.resolve({ data: {} })),
    interceptors: {
      request: {
        use: jest.fn((onFulfilled, onRejected) => {
          requestHandlers.request.push({ onFulfilled, onRejected });
        }),
      },
      response: {
        use: jest.fn((onFulfilled, onRejected) => {
          requestHandlers.response.push({ onFulfilled, onRejected });
        }),
      },
    },
    __handlers: requestHandlers,
  };
  return {
    __esModule: true,
    default: {
      create: jest.fn(() => instance),
      post: jest.fn(() => Promise.resolve({ data: {} })),
    },
    create: jest.fn(() => instance),
    post: jest.fn(() => Promise.resolve({ data: {} })),
  };
});

// Must be imported *after* the mock is declared.
const { authAPI, bankingAPI, twoFactorAPI, userAPI, notificationAPI, scheduledPaymentAPI, beneficiaryAPI, auditAPI, fraudAPI, analyticsAPI } = require('../services/api');

// Capture the axios instance once — api.js calls axios.create() at module load.
// Using `.mock.results[0]` is fragile because jest.clearAllMocks() wipes it,
// so we snapshot the returned instance here and reuse it for every test.
const apiInstance = axios.create.mock.results[0].value;
const getInstance = () => apiInstance;

beforeEach(() => {
  apiInstance.get.mockClear();
  apiInstance.post.mockClear();
  apiInstance.patch.mockClear();
  apiInstance.delete.mockClear();
  localStorage.clear();
});

describe('authAPI', () => {
  test('login posts email + password to /auth/login/', () => {
    authAPI.login('alice@example.com', 'hunter2');
    const inst = getInstance();
    expect(inst.post).toHaveBeenCalledWith('/auth/login/', {
      email: 'alice@example.com',
      password: 'hunter2',
    });
  });

  test('login includes otp when provided', () => {
    authAPI.login('alice@example.com', 'hunter2', '123456');
    expect(getInstance().post).toHaveBeenCalledWith('/auth/login/', {
      email: 'alice@example.com',
      password: 'hunter2',
      otp: '123456',
    });
  });

  test('login omits otp when falsy', () => {
    authAPI.login('alice@example.com', 'hunter2', '');
    const [, body] = getInstance().post.mock.calls[0];
    expect(body).not.toHaveProperty('otp');
  });

  test('register posts to /auth/register/', () => {
    const payload = { email: 'b@x.com', password: 'pw' };
    authAPI.register(payload);
    expect(getInstance().post).toHaveBeenCalledWith('/auth/register/', payload);
  });

  test('logout posts an empty body — refresh comes from the httpOnly cookie', () => {
    authAPI.logout();
    expect(getInstance().post).toHaveBeenCalledWith('/auth/logout/', {});
  });
});

describe('twoFactorAPI', () => {
  test('enroll uses POST (not GET)', () => {
    twoFactorAPI.enroll();
    expect(getInstance().post).toHaveBeenCalledWith('/auth/2fa/enroll/');
    expect(getInstance().get).not.toHaveBeenCalled();
  });

  test('verify sends the code in the body', () => {
    twoFactorAPI.verify('123456');
    expect(getInstance().post).toHaveBeenCalledWith('/auth/2fa/verify/', { code: '123456' });
  });

  test('disable requires both password and code', () => {
    twoFactorAPI.disable('pw', 'AB12CD34');
    expect(getInstance().post).toHaveBeenCalledWith('/auth/2fa/disable/', {
      password: 'pw',
      code: 'AB12CD34',
    });
  });

  test('status hits GET /auth/2fa/status/', () => {
    twoFactorAPI.status();
    expect(getInstance().get).toHaveBeenCalledWith('/auth/2fa/status/');
  });
});

describe('bankingAPI', () => {
  test('getAccounts fetches account list', () => {
    bankingAPI.getAccounts();
    expect(getInstance().get).toHaveBeenCalledWith('/accounts/');
  });

  test('getAccount interpolates id into URL', () => {
    bankingAPI.getAccount('abc-123');
    expect(getInstance().get).toHaveBeenCalledWith('/accounts/abc-123/');
  });

  test('transfer posts to /transactions/transfer/', () => {
    const payload = { sender_account_id: '1', receiver_account_number: '12345678', amount: '10.00' };
    bankingAPI.transfer(payload);
    // Third arg is the empty config when no idempotency key was supplied.
    expect(getInstance().post).toHaveBeenCalledWith('/transactions/transfer/', payload, {});
  });

  test('transfer attaches Idempotency-Key header when provided', () => {
    const payload = { sender_account_id: '1', receiver_account_number: '12345678', amount: '10.00' };
    bankingAPI.transfer(payload, { idempotencyKey: 'idem-123' });
    expect(getInstance().post).toHaveBeenCalledWith(
      '/transactions/transfer/', payload,
      { headers: { 'Idempotency-Key': 'idem-123' } },
    );
  });

  test('deposit posts to /transactions/deposit/', () => {
    bankingAPI.deposit({ account_id: '1', amount: '50.00' });
    expect(getInstance().post).toHaveBeenCalledWith(
      '/transactions/deposit/',
      { account_id: '1', amount: '50.00' }
    );
  });

  test('getTransactions forwards params', () => {
    bankingAPI.getTransactions({ type: 'debit' });
    expect(getInstance().get).toHaveBeenCalledWith('/transactions/', { params: { type: 'debit' } });
  });

  test('toggleRoundUp uses POST on the account-scoped enable endpoint', () => {
    bankingAPI.toggleRoundUp('acc-1');
    expect(getInstance().post).toHaveBeenCalledWith('/accounts/acc-1/enable-roundup/');
  });

  test('getSpendingTrends passes months param', () => {
    bankingAPI.getSpendingTrends('acc-1', 6);
    expect(getInstance().get).toHaveBeenCalledWith(
      '/accounts/acc-1/spending-trends/',
      { params: { months: 6 } }
    );
  });
});

describe('notificationAPI', () => {
  test('unreadCount uses the /unread-count/ suffix', () => {
    notificationAPI.unreadCount();
    expect(getInstance().get).toHaveBeenCalledWith('/notifications/unread-count/');
  });

  test('markRead posts with the notification id', () => {
    notificationAPI.markRead('n-1');
    expect(getInstance().post).toHaveBeenCalledWith('/notifications/n-1/read/');
  });

  test('markAllRead hits the bulk endpoint', () => {
    notificationAPI.markAllRead();
    expect(getInstance().post).toHaveBeenCalledWith('/notifications/mark-all-read/');
  });

  test('delete uses DELETE verb', () => {
    notificationAPI.delete('n-1');
    expect(getInstance().delete).toHaveBeenCalledWith('/notifications/n-1/');
  });
});

describe('scheduledPaymentAPI', () => {
  test('pause posts to the pause action', () => {
    scheduledPaymentAPI.pause('sp-1');
    expect(getInstance().post).toHaveBeenCalledWith('/scheduled-payments/sp-1/pause/');
  });

  test('resume posts to the resume action', () => {
    scheduledPaymentAPI.resume('sp-1');
    expect(getInstance().post).toHaveBeenCalledWith('/scheduled-payments/sp-1/resume/');
  });

  test('cancel deletes the resource (soft cancel on server)', () => {
    scheduledPaymentAPI.cancel('sp-1');
    expect(getInstance().delete).toHaveBeenCalledWith('/scheduled-payments/sp-1/');
  });
});

describe('beneficiaryAPI / auditAPI / fraudAPI', () => {
  test('beneficiaryAPI.create posts to /beneficiaries/', () => {
    beneficiaryAPI.create({ nickname: 'Mom' });
    expect(getInstance().post).toHaveBeenCalledWith('/beneficiaries/', { nickname: 'Mom' });
  });

  test('auditAPI.list forwards query params', () => {
    auditAPI.list({ action: 'login' });
    expect(getInstance().get).toHaveBeenCalledWith('/audit/', { params: { action: 'login' } });
  });

  test('fraudAPI.resolveAlert posts resolution payload', () => {
    fraudAPI.resolveAlert('fa-1', { status: 'resolved' });
    expect(getInstance().post).toHaveBeenCalledWith(
      '/fraud/alerts/fa-1/resolve/',
      { status: 'resolved' }
    );
  });
});

describe('analyticsAPI', () => {
  test('contributeGoal wraps amount in request body', () => {
    analyticsAPI.contributeGoal('goal-1', 50);
    expect(getInstance().post).toHaveBeenCalledWith(
      '/analytics/goals/goal-1/contribute/',
      { amount: 50 }
    );
  });

  test('getWellness hits /analytics/wellness/', () => {
    analyticsAPI.getWellness();
    expect(getInstance().get).toHaveBeenCalledWith('/analytics/wellness/');
  });
});
