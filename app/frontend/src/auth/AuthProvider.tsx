import { lazy, Suspense, useCallback, useMemo, useState, type ReactNode } from 'react';
import { parseMe } from '../api/me';
import { CenteredMessage } from '../ui/CenteredMessage';
import { Spinner } from '../ui/Spinner';
import { AuthContext, type AuthContextValue, type SessionUser } from './AuthContext';

const useLocalKeyAuth =
  import.meta.env.MODE === 'local-app' && import.meta.env.VITE_LOCAL_AUTH_MODE === 'key';
const FirebaseAuthProvider = useLocalKeyAuth ? null : lazy(() => import('./FirebaseAuthProvider'));

function LocalAuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<SessionUser | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const signInWithPassword = useCallback(async (_email: string, key: string) => {
    const token = key.trim();
    const response = await fetch('/me', {
      headers: { Authorization: 'Bearer ' + token },
      redirect: 'error',
      signal: AbortSignal.timeout(15_000),
    });
    if (response.status === 401) throw new Error('The local access key is incorrect.');
    if (!response.ok) throw new Error('Could not connect to the local app.');
    const data: unknown = await response.json();
    const me = parseMe(data);
    if (me.provider !== 'local') throw new Error('Start the backend in local mode.');
    setUser({
      uid: me.uid,
      email: null,
      getIdToken: () => Promise.resolve(token),
      getIdTokenResult: () => Promise.resolve({ signInProvider: 'local', claims: {} }),
    });
    setNotice(null);
  }, []);

  const signOut = useCallback((message?: string) => {
    setUser(null);
    setNotice(message ?? null);
    return Promise.resolve();
  }, []);

  const value = useMemo<AuthContextValue>(() => ({
    user,
    status: user ? 'signed-in' : 'signed-out',
    notice,
    signInWithPassword,
    signOut,
    signInWithGoogle: () => Promise.reject(new Error('Use the local access key.')),
  }), [user, notice, signInWithPassword, signOut]);

  return <AuthContext value={value}>{children}</AuthContext>;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  if (!FirebaseAuthProvider) return <LocalAuthProvider>{children}</LocalAuthProvider>;
  return (
    <Suspense fallback={<CenteredMessage title="Loading…" icon={<Spinner />} busy />}>
      <FirebaseAuthProvider>{children}</FirebaseAuthProvider>
    </Suspense>
  );
}
