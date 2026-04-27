/**
 * LoginPage — 2-step credential → OTP flow. Covers: first-step submission,
 * OTP step activation when server flags otp_required, invalid OTP rendering,
 * and direct login when 2FA is disabled.
 */
import React from 'react';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import LoginPage from '../pages/LoginPage';
import { AuthProvider } from '../context/AuthContext';

jest.mock('jwt-decode', () => ({
  jwtDecode: jest.fn(),
}));
// Import mocks so we can reinstate the implementation after clearAllMocks.
const jwtDecodeModule = require('jwt-decode');

jest.mock('../services/api', () => ({
  authAPI: {
    login: jest.fn(),
    register: jest.fn(),
    logout: jest.fn(() => Promise.resolve({ data: {} })),
  },
  userAPI: {
    getProfile: jest.fn(() => Promise.resolve({ data: {} })),
  },
  // AuthContext now imports these from api.js — provide stubs so the
  // module loads without ReferenceError.
  setAccessToken: jest.fn(),
  clearAccessToken: jest.fn(),
  silentRefresh: jest.fn(() => Promise.reject(new Error('no session'))),
}));

const mockNavigate = jest.fn();
jest.mock('react-router-dom', () => {
  const actual = jest.requireActual('react-router-dom');
  return { ...actual, useNavigate: () => mockNavigate };
});

const { authAPI } = require('../services/api');

const renderLogin = () =>
  render(
    <MemoryRouter>
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    </MemoryRouter>
  );

beforeEach(() => {
  jest.clearAllMocks();
  localStorage.clear();
  // Reinstate jwtDecode default for every test (clearAllMocks wipes it).
  jwtDecodeModule.jwtDecode.mockImplementation(() => ({
    email: 'alice@example.com',
    role: 'customer',
    full_name: 'Alice',
  }));
});

describe('LoginPage', () => {
  test('renders email + password fields on first load', () => {
    renderLogin();
    expect(screen.getByPlaceholderText(/you@example.com/i)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/enter your password/i)).toBeInTheDocument();
    expect(screen.queryByPlaceholderText(/authenticator/i)).not.toBeInTheDocument();
  });

  test('logs in directly and navigates to /dashboard when 2FA is off', async () => {
    authAPI.login.mockImplementation(() =>
      Promise.resolve({ data: { access: 'a.b.c', refresh: 'r.t.k' } })
    );

    renderLogin();
    await userEvent.type(
      screen.getByPlaceholderText(/you@example.com/i),
      'alice@example.com'
    );
    await userEvent.type(
      screen.getByPlaceholderText(/enter your password/i),
      'Customer123!'
    );
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => expect(authAPI.login).toHaveBeenCalled());
    const [email, password, otp] = authAPI.login.mock.calls[0];
    expect(email).toBe('alice@example.com');
    expect(password).toBe('Customer123!');
    expect(otp).toBeUndefined();
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('/dashboard'), {
      timeout: 3000,
    });
  });

  test('pivots to OTP step when the server returns otp_required', async () => {
    authAPI.login.mockRejectedValueOnce({
      response: { data: { otp_required: true, detail: '2FA required' } },
    });

    renderLogin();
    await userEvent.type(
      screen.getByPlaceholderText(/you@example.com/i),
      'alice@example.com'
    );
    await userEvent.type(
      screen.getByPlaceholderText(/enter your password/i),
      'Customer123!'
    );
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() =>
      expect(screen.getByPlaceholderText(/authenticator/i)).toBeInTheDocument()
    );
    // Email/password fields are hidden once we're on the OTP step.
    expect(screen.queryByPlaceholderText(/you@example.com/i)).not.toBeInTheDocument();
    // No error shown on *first* pivot — we don't know yet if the user typed anything wrong.
    expect(screen.queryByText(/invalid/i)).not.toBeInTheDocument();
  });

  test('shows "Invalid two-factor code" when OTP is wrong', async () => {
    // First attempt: server asks for 2FA.
    authAPI.login
      .mockRejectedValueOnce({ response: { data: { otp_required: true } } })
      .mockRejectedValueOnce({ response: { data: { otp: ['bad code'] } } });

    renderLogin();
    await userEvent.type(
      screen.getByPlaceholderText(/you@example.com/i),
      'alice@example.com'
    );
    await userEvent.type(
      screen.getByPlaceholderText(/enter your password/i),
      'Customer123!'
    );
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }));

    const otpInput = await screen.findByPlaceholderText(/authenticator/i);
    await userEvent.type(otpInput, '000000');
    await userEvent.click(screen.getByRole('button', { name: /verify & sign in/i }));

    await waitFor(() =>
      expect(screen.getByText(/invalid two-factor code/i)).toBeInTheDocument()
    );
  });

  test('"Back" returns the user to the credentials step', async () => {
    authAPI.login.mockRejectedValueOnce({
      response: { data: { otp_required: true } },
    });

    renderLogin();
    await userEvent.type(
      screen.getByPlaceholderText(/you@example.com/i),
      'alice@example.com'
    );
    await userEvent.type(
      screen.getByPlaceholderText(/enter your password/i),
      'Customer123!'
    );
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }));
    await screen.findByPlaceholderText(/authenticator/i);

    await userEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(screen.getByPlaceholderText(/you@example.com/i)).toBeInTheDocument();
  });

  test('strips whitespace from OTP input', async () => {
    authAPI.login.mockRejectedValueOnce({
      response: { data: { otp_required: true } },
    });
    renderLogin();
    await userEvent.type(
      screen.getByPlaceholderText(/you@example.com/i),
      'alice@example.com'
    );
    await userEvent.type(
      screen.getByPlaceholderText(/enter your password/i),
      'Customer123!'
    );
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }));
    const otpInput = await screen.findByPlaceholderText(/authenticator/i);

    await userEvent.type(otpInput, '123 456');
    expect(otpInput).toHaveValue('123456');
  });

  test('shows server error message on bad credentials', async () => {
    authAPI.login.mockRejectedValueOnce({
      response: { data: { detail: 'No active account found with the given credentials' } },
    });

    renderLogin();
    await userEvent.type(
      screen.getByPlaceholderText(/you@example.com/i),
      'alice@example.com'
    );
    await userEvent.type(
      screen.getByPlaceholderText(/enter your password/i),
      'wrongpw'
    );
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() =>
      expect(screen.getByText(/no active account/i)).toBeInTheDocument()
    );
  });
});
