import {
  GoogleAuthProvider,
  onAuthStateChanged,
  signOut as firebaseSignOut,
  signInWithEmailAndPassword,
  signInWithPopup,
  type User,
} from 'firebase/auth';
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { AuthContext, type AuthContextValue, type AuthStatus } from './AuthContext';

interface AuthState {
  status: AuthStatus;
  user: User | null;
}

export default function FirebaseAuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading', user: null });
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let unsubscribe: (() => void) | undefined;
    void import('../config/firebase').then(({ auth }) => {
      if (cancelled) return;
      unsubscribe = onAuthStateChanged(auth, (user) => {
        setState(user ? { status: 'signed-in', user } : { status: 'signed-out', user: null });
      });
    });
    return () => {
      cancelled = true;
      unsubscribe?.();
    };
  }, []);

  const signInWithGoogle = useCallback(async () => {
    setNotice(null);
    const provider = new GoogleAuthProvider();
    provider.setCustomParameters({ prompt: 'select_account' });
    const { auth } = await import('../config/firebase');
    await signInWithPopup(auth, provider);
  }, []);

  const signInWithPassword = useCallback(async (email: string, password: string) => {
    setNotice(null);
    const { auth } = await import('../config/firebase');
    await signInWithEmailAndPassword(auth, email.trim(), password);
  }, []);

  const signOut = useCallback(async (message?: string) => {
    setNotice(message ?? null);
    const { auth } = await import('../config/firebase');
    await firebaseSignOut(auth);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({ ...state, notice, signInWithGoogle, signInWithPassword, signOut }),
    [state, notice, signInWithGoogle, signInWithPassword, signOut],
  );

  return <AuthContext value={value}>{children}</AuthContext>;
}
