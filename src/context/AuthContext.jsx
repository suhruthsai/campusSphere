// ── AuthContext — who is signed in (JWT in an HttpOnly cookie) ────────────────────
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { attemptCode, attemptLogin, getStoredUser, signOut, validateSession } from '../utils/auth.js';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  // Optimistically show the cached user, then confirm the session with the backend.
  const [user,    setUser]    = useState(getStoredUser);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    validateSession().then((u) => {
      if (!cancelled) { setUser(u); setLoading(false); }
    });
    return () => { cancelled = true; };
  }, []);

  const login = useCallback(async (email, password) => {
    const { user: u, ticket } = await attemptLogin(email, password);
    if (u) setUser(u);
    return { ticket };      // set when the account still needs its authenticator-app code
  }, []);

  const loginWithCode = useCallback(async (ticket, code) => {
    setUser(await attemptCode(ticket, code));
  }, []);

  // After a change on the server (e.g. a new password), reload who I am
  const refreshUser = useCallback(async () => {
    const u = await validateSession();
    if (u) setUser(u);
    return u;
  }, []);

  const logout = useCallback(() => {
    signOut();
    setUser(null);
  }, []);

  const value = useMemo(() => ({
    user,
    loading,
    login,
    loginWithCode,
    logout,
    refreshUser,
    isAdmin:   user?.role === 'admin',
    isFaculty: user?.role === 'faculty',
    isStudent: user?.role === 'student',
    isStaff:   user?.role === 'staff',
  }), [user, loading, login, loginWithCode, logout, refreshUser]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
