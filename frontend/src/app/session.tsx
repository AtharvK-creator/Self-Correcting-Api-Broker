'use client';

import { Navigation, Role } from './ops';
import { useEffect, useState } from 'react';
import { Scope, setSession, signIn } from '@/lib/api';

export default function Session({ children }: { children: React.ReactNode }) {
  const [account, setAccount] = useState<{ token: string; scopes: Scope[]; index: number }>();
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  function logout() {
    setSession();
    setAccount(undefined);
    setMessage('');
  }

  useEffect(() => {
    window.addEventListener('scap-expired', logout);
    return () => window.removeEventListener('scap-expired', logout);
  }, []);

  async function login(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setBusy(true);
    setMessage('');
    try {
      const result = await signIn(String(form.get('username')), String(form.get('password')));
      setSession(result.token, result.scopes[0]);
      setAccount({ ...result, index: 0 });
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Unable to sign in.');
    } finally {
      setBusy(false);
    }
  }

  if (!account) return (
    <main className="signin">
      <form onSubmit={login}>
        <strong>SCAB <span>2.0</span></strong>
        <h1>Sign in to API Broker</h1>
        <label>Username<input name="username" autoComplete="username" required /></label>
        <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
        {message && <p role="alert">{message}</p>}
        <button disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </main>
  );

  return <Role.Provider value={account.scopes[account.index].role}>
    <div className="scope-bar"><strong>SCAB <span>2.0</span></strong>
      <span>{account.scopes[account.index].role}</span>
      <select aria-label="Application and environment" value={account.index} onChange={e => {
        const index = Number(e.target.value);
        setSession(account.token, account.scopes[index]);
        setAccount({ ...account, index });
      }}>
        {account.scopes.map((scope, index) =>
          <option key={scope.environment_id} value={index}>{scope.application} / {scope.environment}</option>)}
      </select>
      <button onClick={logout}>Sign out</button>
    </div>
    <Navigation />
    <div key={account.scopes[account.index].environment_id}>{children}</div>
  </Role.Provider>;
}
