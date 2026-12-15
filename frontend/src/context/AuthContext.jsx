import { createContext, useCallback, useEffect, useRef, useState } from 'react';
import { getMeRequest, loginRequest, logoutRequest } from '../api/auth.js';
import { setCsrfToken, setUnauthorizedHandler } from '../api/client.js';
import { clearAuthenticatedCache } from '../api/queryClient.js';

export const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [status, setStatus] = useState('checking'); // 'checking' | 'authenticated' | 'unauthenticated'
  const [sessionNotice, setSessionNotice] = useState('');
  const lastAccountIdRef = useRef(null);

  const restoreSession = useCallback(async () => {
    try {
      const me = await getMeRequest();
      if (lastAccountIdRef.current && lastAccountIdRef.current !== me.id) {
        await clearAuthenticatedCache();
      }
      lastAccountIdRef.current = me.id;
      setUser(me);
      setStatus('authenticated');
      setSessionNotice('');
    } catch {
      lastAccountIdRef.current = null;
      setCsrfToken(null);
      await clearAuthenticatedCache();
      setUser(null);
      setStatus('unauthenticated');
    }
  }, []);

  useEffect(() => {
    restoreSession();
  }, [restoreSession]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      lastAccountIdRef.current = null;
      clearAuthenticatedCache();
      setUser((prev) => {
        if (prev) {
          setSessionNotice('Your session has expired. Please sign in again.');
        }
        return null;
      });
      setStatus('unauthenticated');
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  const login = useCallback(async ({ username, password }) => {
    const data = await loginRequest({ username, password });
    if (lastAccountIdRef.current && lastAccountIdRef.current !== data.user.id) {
      await clearAuthenticatedCache();
    } else if (!lastAccountIdRef.current) {
      // Ensure no pre-existing cache carries over across sign-ins
      await clearAuthenticatedCache();
    }
    lastAccountIdRef.current = data.user.id;
    setUser(data.user);
    setStatus('authenticated');
    setSessionNotice('');
    return data.user;
  }, []);

  const logout = useCallback(async () => {
    // Cancel in-flight queries first so logging out aborts pending fetches cleanly
    await clearAuthenticatedCache();
    try {
      await logoutRequest();
    } finally {
      lastAccountIdRef.current = null;
      setCsrfToken(null);
      await clearAuthenticatedCache();
      setUser(null);
      setStatus('unauthenticated');
      setSessionNotice('');
    }
  }, []);

  const clearSessionNotice = useCallback(() => setSessionNotice(''), []);

  return (
    <AuthContext.Provider
      value={{
        user,
        status,
        isAuthenticated: status === 'authenticated',
        sessionNotice,
        clearSessionNotice,
        login,
        logout,
        restoreSession,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}
