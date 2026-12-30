/**
 * API client — thin wrapper around fetch with base URL + correlation IDs.
 */

const BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000';

export interface Scope {
  application: string;
  environment: string;
  application_id: string;
  environment_id: string;
  role: string;
}

let session: { token: string; scope: Scope } | undefined;

export function setSession(token?: string, scope?: Scope) {
  session = token && scope ? { token, scope } : undefined;
}

export async function signIn(username: string, password: string) {
  const login = await fetch(`${BASE_URL}/api/v1/auth/token`, {
    method: 'POST', body: new URLSearchParams({ username, password }), redirect: 'error',
  });
  if (!login.ok) throw new Error('Sign-in failed. Check your account details.');
  const { access_token: token } = await login.json();
  const res = await fetch(`${BASE_URL}/api/v1/auth/scopes`, {
    headers: { Authorization: `Bearer ${token}` }, cache: 'no-store', redirect: 'error',
  });
  if (!res.ok) throw new Error('Could not load assigned environments.');
  const scopes: Scope[] = await res.json();
  if (!scopes.length) throw new Error('Ask your operator to assign an application and environment.');
  return { token, scopes };
}

export async function scopedFetch(path: string, options?: RequestInit) {
  const current = session;
  if (!current || !path.startsWith('/')) throw new Error('Sign in to continue.');
  const headers = new Headers(options?.headers);
  headers.set('Authorization', `Bearer ${current.token}`);
  headers.set('X-Application-ID', current.scope.application_id);
  headers.set('X-Environment-ID', current.scope.environment_id);
  const res = await fetch(`${BASE_URL}${path}`, {
    ...options, headers, cache: 'no-store', redirect: 'error',
  });
  if (session !== current) throw new Error('Session changed.');
  if (res.status === 401) window.dispatchEvent(new Event('scap-expired'));
  return res;
}

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const correlationId = crypto.randomUUID();
  const res = await scopedFetch(path, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'X-Correlation-ID': correlationId,
      ...(options?.headers || {}),
    },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(typeof err.detail==='string' ? err.detail : res.status===422?'Check the supplied fields.': `HTTP ${res.status}`);
  }
  return res.json();
}

export const api = {
  health: {
    live: () => apiFetch<{ status: string; uptime_seconds: number; version: string }>('/health'),
    ready: () => apiFetch<{ status: string; database: string; llm_provider: string }>('/health/ready'),
  },
  analytics: {
    summary: () =>
      apiFetch<{
        total_requests: number;
        total_success: number;
        total_failures: number;
        success_rate: number | null;
        total_recovery_attempts: number;
        total_recovered: number;
        recovery_rate: number | null;
        llm_invocations: number;
        llm_escalation_rate: number | null;
      }>('/api/v1/analytics/summary'),
  },
  apis: {
    list: (all=false) => apiFetch<Api[]>('/api/v1/apis'+(all?'?include_inactive=true':'')),
    create: (payload: ApiCreate) =>
      apiFetch<Api>('/api/v1/apis', { method: 'POST', body: JSON.stringify(payload) }),
  },
  memory: {
    list: (params?: { maturity?: string; limit?: number }) => {
      const q = new URLSearchParams();
      if (params?.maturity) q.set('maturity', params.maturity);
      if (params?.limit) q.set('limit', String(params.limit));
      return apiFetch<RecoveryCase[]>(`/api/v1/recovery-memory?${q}`);
    },
  },
};

export interface Api {
  id: string;
  name: string;
  description: string | null;
  base_url: string;
  registered_host: string;
  is_active: boolean;
}

export interface ApiCreate {
  name: string;
  base_url: string;
  registered_host: string;
  description?: string;
}

export interface RecoveryCase {
  graph_node_id?: string;
  id: string;
  failure_signature: string;
  source: string;
  model_provider: string | null;
  maturity: string;
  confidence: number;
  success_count: number;
  failure_count: number;
  reuse_count: number;
  last_used_at: string | null;
  created_at: string;
}
