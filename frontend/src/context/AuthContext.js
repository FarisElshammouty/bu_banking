import React, { createContext, useContext, useState, useCallback, useEffect } from 'react';
import { jwtDecode } from 'jwt-decode';
import {
  authAPI,
  userAPI,
  setAccessToken,
  clearAccessToken,
  silentRefresh,
} from '../services/api';

const AuthContext = createContext(null);

// Key under which we keep a NON-SENSITIVE marker that "this browser
// previously logged in." We use it to decide whether to attempt a
// silent refresh on app load. The actual session lives in the
// httpOnly refresh cookie + an in-memory access token.
const SESSION_USER_KEY = 'user';

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within AuthProvider');
  return context;
};

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(() => {
    const stored = localStorage.getItem(SESSION_USER_KEY);
    return stored ? JSON.parse(stored) : null;
  });
  // `bootstrapping` is true while we attempt the silent refresh on
  // initial mount — guards routes from flashing the login page when
  // the user actually has a valid refresh cookie.
  const [bootstrapping, setBootstrapping] = useState(
    () => !!localStorage.getItem(SESSION_USER_KEY),
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // ─── Session bootstrap ──────────────────────────────────────────────
  //
  // On first mount, if we have a "user was logged in here before"
  // marker, attempt a silent refresh. Success → restore session
  // (the cookie is still valid). Failure → drop the marker and
  // require a fresh login.
  useEffect(() => {
    let cancelled = false;
    const stored = localStorage.getItem(SESSION_USER_KEY);
    if (!stored) return;

    (async () => {
      try {
        await silentRefresh();
        // Refresh worked — pull a fresh profile so the in-memory
        // user object reflects any server-side changes (role flip,
        // verification, etc.) since the last visit.
        try {
          const profileRes = await userAPI.getProfile();
          if (!cancelled) {
            const fresh = profileRes.data;
            setUser(fresh);
            localStorage.setItem(SESSION_USER_KEY, JSON.stringify(fresh));
          }
        } catch {
          /* keep existing cached user; profile refetch is best-effort */
        }
      } catch {
        // Refresh failed — cookie is gone or invalid. Wipe local state.
        if (!cancelled) {
          clearAccessToken();
          localStorage.removeItem(SESSION_USER_KEY);
          setUser(null);
        }
      } finally {
        if (!cancelled) setBootstrapping(false);
      }
    })();

    return () => { cancelled = true; };
  }, []);

  const login = useCallback(async (email, password, otp) => {
    setLoading(true);
    setError(null);
    try {
      const { data } = await authAPI.login(email, password, otp);

      // Store access token in MEMORY ONLY. Refresh lives in the
      // httpOnly cookie the server set on this same response.
      setAccessToken(data.access);

      // Decode user info from the access token so we have something
      // to render even before the profile request comes back.
      const decoded = jwtDecode(data.access);
      const userData = {
        email: decoded.email,
        role: decoded.role,
        fullName: decoded.full_name,
      };

      // Fetch full profile (best effort — token data is enough to render).
      try {
        const profileRes = await userAPI.getProfile();
        Object.assign(userData, profileRes.data);
      } catch {}

      setUser(userData);
      localStorage.setItem(SESSION_USER_KEY, JSON.stringify(userData));
      return userData;
    } catch (err) {
      const responseData = err.response?.data;
      // 2FA challenge — surface to caller without setting global error
      if (responseData?.otp_required || responseData?.otp) {
        const otpError = new Error(
          responseData?.otp && !responseData?.otp_required
            ? 'Invalid two-factor code.'
            : 'Two-factor authentication required.'
        );
        otpError.otpRequired = true;
        throw otpError;
      }
      const message = responseData?.detail || 'Login failed. Please check your credentials.';
      setError(message);
      throw new Error(message);
    } finally {
      setLoading(false);
    }
  }, []);

  const register = useCallback(async (formData) => {
    setLoading(true);
    setError(null);
    try {
      const { data } = await authAPI.register(formData);
      // Server already set the refresh cookie on this response;
      // we only need to keep the access token in memory.
      setAccessToken(data.tokens.access);

      const userData = data.user;
      setUser(userData);
      localStorage.setItem(SESSION_USER_KEY, JSON.stringify(userData));
      return userData;
    } catch (err) {
      const errors = err.response?.data;
      const message = typeof errors === 'object'
        ? Object.values(errors).flat().join(' ')
        : 'Registration failed.';
      setError(message);
      throw new Error(message);
    } finally {
      setLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      // Server reads refresh from the cookie and blacklists it,
      // then issues Set-Cookie to clear it. No body needed.
      await authAPI.logout();
    } catch {
      /* swallow — we still want to clear local state */
    } finally {
      clearAccessToken();
      localStorage.removeItem(SESSION_USER_KEY);
      setUser(null);
    }
  }, []);

  const value = {
    user,
    loading,
    error,
    bootstrapping,
    login,
    register,
    logout,
    isAuthenticated: !!user,
    role: user?.role || null,
    isCustomer: user?.role === 'customer',
    isTeller: user?.role === 'teller',
    isCompliance: user?.role === 'compliance',
    isAdmin: user?.role === 'admin',
    isStaff: ['teller', 'compliance', 'admin'].includes(user?.role),
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};
