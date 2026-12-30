'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { createContext, useContext, useEffect, useState, ReactNode } from 'react';
import { scopedFetch } from '@/lib/api';

export const Role = createContext('');
export function useAccess() {
  const role = useContext(Role);
  return {
    admin: role === 'ADMIN',
    write: ['ADMIN', 'DEVELOPER'].includes(role),
    review: ['ADMIN', 'REVIEWER'].includes(role),
  };
}

export function Navigation() {
  const here = usePathname();
  const { admin, write, review } = useAccess();
  const links = [
    ['dashboard', 'Overview'],
    ['graph', 'Graph'],
    ...(process.env.NEXT_PUBLIC_SCAB_DEMO === '1' ? [['traces', 'Demo traces']] : []),
    ['requests', 'Requests'],
    ['operations', 'Reconciliation'],
    ['apis', 'APIs'],
    ...(write ? [['broker', 'Broker']] : []),
    ['recovery-memory', 'Memory'],
    ['evaluation', 'Evaluation'],
    ...(review || write ? [['approvals', 'Approvals']] : []),
    ['policies', 'Policies'],
    ...(admin ? [['patterns', 'Patterns']] : []),
    ['audit', 'Audit'],
    ['settings', 'Settings'],
  ];
  return (
    <nav className="navigation" aria-label="Workspace">
      {links.map(([path, label]) => (
        <Link key={path} href={'/' + path} aria-current={here.split('/')[1] === path ? 'page' : undefined}>
          {label}
        </Link>
      ))}
    </nav>
  );
}

export async function request<T>(
  path: string,
  method = 'GET',
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const res = await scopedFetch('/api/v1/' + path, {
    method,
    signal,
    ...(body === undefined
      ? {}
      : { body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } }),
  });
  if (!res.ok) {
    const errors: Record<number, string> = {
      401: 'Sign in again.',
      403: 'Your role cannot perform this action.',
      404: 'Record unavailable in this environment.',
      409: 'Conflict. Refresh and check the current state.',
      422: 'Check the supplied fields.',
      429: 'Rate limit reached. Try again later.',
    };
    const detail = await res.json().catch(() => null);
    throw new Error(
      [409, 422].includes(res.status) && typeof detail?.detail === 'string'
        ? detail.detail
        : errors[res.status] || 'Service unavailable. Try again.',
    );
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export function useResource<T>(path: string, interval = 0) {
  const [revision, reload] = useState(0);
  const [result, set] = useState<{ path: string; data?: T; error?: string; time?: string }>({ path });
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function read() {
      try {
        const data = await request<T>(path, 'GET', undefined, controller.signal);
        if (!controller.signal.aborted) set({ path, data, time: new Date().toLocaleTimeString() });
      } catch (e) {
        if (!controller.signal.aborted)
          set((old) => ({ ...(old.path === path ? old : { path }), error: (e as Error).message }));
      } finally {
        if (interval && !controller.signal.aborted) timer = setTimeout(read, interval);
      }
    }
    read();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [path, revision, interval]);
  const { data, error, time } =
    result.path === path ? result : { data: undefined, error: undefined, time: undefined };
  const refresh = () => reload((r) => r + 1);
  const state = error ? (
    <p role="alert">
      {time && 'Showing stale data from ' + time + '. '}
      {error} <button onClick={refresh}>Retry</button>
    </p>
  ) : data === undefined ? (
    <p role="status">Loading…</p>
  ) : null;
  return { data, state, refresh, time };
}

export function Panel({ title, children, info }: { title: string; children: ReactNode; info?: string }) {
  return (
    <main className="ops">
      <h1>{title}</h1>
      {info && <p>{info}</p>}
      {children}
    </main>
  );
}

export function Pages({
  offset,
  set,
  size,
  more,
}: {
  offset: number;
  set: (n: number) => void;
  size: number;
  more: boolean;
}) {
  return offset || more ? (
    <div className="tools">
      <button disabled={!offset} onClick={() => set(offset - size)}>
        Previous
      </button>
      Page {1 + offset / size}
      <button disabled={!more} onClick={() => set(offset + size)}>
        Next
      </button>
    </div>
  ) : null;
}

export function useAction(refresh: () => void) {
  const [busy, lock] = useState(false);
  const [message, notify] = useState('');
  async function act(path: string, method: string, body?: unknown, confirmText?: string) {
    if (busy || (confirmText && !window.confirm(confirmText))) return false;
    lock(true);
    notify('');
    try {
      await request(path, method, body);
      notify('Saved.');
      refresh();
      return true;
    } catch (e) {
      notify((e as Error).message);
      return false;
    } finally {
      lock(false);
    }
  }
  return { act, busy, notice: message && <p role="status">{message}</p> };
}
