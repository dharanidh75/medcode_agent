import { useEffect, useState } from 'react';
import { Activity } from 'lucide-react';
import { supabase, isSupabaseConfigured } from './supabaseClient';
import './session.css';

export default function SessionGate({ children }) {
  const [session, setSession] = useState(undefined);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!isSupabaseConfigured) return;
    const { data } = supabase.auth.onAuthStateChange((_, next) => {
      setSession(next);
      setError('');
    });
    return () => data.subscription.unsubscribe();
  }, []);

  async function signIn(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError('');
    try {
      const result = await supabase.auth.signInWithPassword({
        email: form.get('email').trim(), password: form.get('password')
      });
      if (result.error) setError('Sign-in failed. Check your email and password.');
    } catch {
      setError('Sign-in is unavailable. Please retry.');
    } finally {
      setBusy(false);
    }
  }

  if (!isSupabaseConfigured) return <p role="alert">Configure Supabase to enable sign-in.</p>;
  if (session === undefined) return <p role="status">Checking session…</p>;
  if (session && !session.user.is_anonymous) return children(session.user);

  return <main className="session-gate">
    <form onSubmit={signIn}>
      <strong><Activity aria-hidden="true" size={20} /> MedCode</strong>
      <h1>Sign in to your workspace</h1>
      <label>Email<input type="email" name="email" autoComplete="email" required /></label>
      <label>Password<input type="password" name="password" autoComplete="current-password" required /></label>
      {error && <p role="alert">{error}</p>}
      <button type="submit" className="btn-primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      <small>Need access? Ask your administrator for an account.</small>
    </form>
  </main>;
}
