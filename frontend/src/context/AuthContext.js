import React, { createContext, useContext, useState, useCallback, useEffect } from 'react';
import { jwtDecode } from 'jwt-decode';
import { authAPI, userAPI } from '../services/api';

const AuthContext = createContext(null);

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within AuthProvider');
  return context;
};

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(() => {
    const stored = localStorage.getItem('user');
    return stored ? JSON.parse(stored) : null;
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // Decode role from token
  const getTokenData = useCallback(() => {
    try {
      const tokens = JSON.parse(localStorage.getItem('tokens') || '{}');
      if (tokens.access) return jwtDecode(tokens.access);
    } catch {}
    return null;
  }, []);

  // Check if token is expired
  useEffect(() => {
    const tokenData = getTokenData();
    if (tokenData && tokenData.exp * 1000 < Date.now()) {
      logout();
    }
  }, []); // eslint-disable-line

  const login = useCallback(async (email, password) => {
    setLoading(true);
    setError(null);
    try {
      const { data } = await authAPI.login(email, password);
      const tokens = { access: data.access, refresh: data.refresh };
      localStorage.setItem('tokens', JSON.stringify(tokens));

      // Decode user info from token
      const decoded = jwtDecode(data.access);
      const userData = {
        email: decoded.email,
        role: decoded.role,
        fullName: decoded.full_name,
      };

      // Fetch full profile
      try {
        const profileRes = await userAPI.getProfile();
        Object.assign(userData, profileRes.data);
      } catch {}

      setUser(userData);
      localStorage.setItem('user', JSON.stringify(userData));
      return userData;
    } catch (err) {
      const message = err.response?.data?.detail || 'Login failed. Please check your credentials.';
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
      const tokens = data.tokens;
      localStorage.setItem('tokens', JSON.stringify(tokens));

      const userData = data.user;
      setUser(userData);
      localStorage.setItem('user', JSON.stringify(userData));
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
      const tokens = JSON.parse(localStorage.getItem('tokens') || '{}');
      if (tokens.refresh) {
        await authAPI.logout(tokens.refresh);
      }
    } catch {} finally {
      localStorage.removeItem('tokens');
      localStorage.removeItem('user');
      setUser(null);
    }
  }, []);

  const value = {
    user,
    loading,
    error,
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
