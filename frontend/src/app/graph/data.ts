import { useEffect, useState } from 'react';
import { scopedFetch } from '@/lib/api';

export type Node = { id: string; label: string; type: string; attributes: Record<string, string | number> };
export type Edge = {
  source: string; target: string; edge_type: string; evidence_count: number; weight: number;
  confidence: number; verification: string; origin: string; created_at: string;
};
export type Slice = {
  root_id: string; nodes: Node[]; edges: Edge[]; is_truncated: boolean;
  next_after: string | null; frontier_overflow_count: number; truncation_reasons: string[];
};
export type Overview = {
  total_apis: number; total_endpoints: number; total_patterns: number; new_patterns: number;
  failed: number; mean_recovery_ms: number | null; without_llm: number; reuse: number;
  blocked: number; approval_required: number;
  clusters: { failure_class: string; pattern_count: number; event_count_24h: number; primary_apis: string[] }[];
};
export type Inspection = {
  created_at: string; days: { date: string; count: number }[];
  cases: { id: string; node?: string; maturity: string; source: string; confidence: number; reuse: number }[];
  recent: { correlation_id: string; method: string; created_at: string; http_status: number | null; attempt_number: number }[];
};

export async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await scopedFetch('/api/v1/graph/' + path, {signal});
  if (!response.ok) throw new Error(response.status === 404 ? 'No matching record in this environment.'
    : 'Could not load graph data (HTTP ' + response.status + '). Try again.');
  return response.json();
}

export function useData<T>(path: string): {data?: T; error?: string} {
  const [result, set] = useState<{ path: string; data?: T; error?: string }>();
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    get<T>(path, controller.signal).then(data => {
      if (!controller.signal.aborted) set({path, data});
    }).catch(e => {
      if (!controller.signal.aborted) set({path, error: e.message});
    });
    return () => controller.abort();
  }, [path]);
  return result?.path === path ? result : {};
}

export const when = (date: string) => new Date(date).toLocaleString();
export const ms = (value: number | null) => value == null ? '—' : Math.round(value * 10) / 10 + ' ms';
export const pct = (value: number) => Math.round(value * 100) + '%';
export const edgeKey = (e: Edge) => [e.source, e.target, e.edge_type].join(':');
export const colors: Record<string, string> = {
  APPLICATION: '#b4a0ff', API: '#68acff', ENDPOINT: '#42d9dc',
  FAILURE_PATTERN: '#ff987c', RECOVERY_CASE: '#6de2ad', ERROR_TYPE: '#f5c75f',
};

// Keep shared descendants reachable when one branch collapses. A cycle is visited once.
export function visible(root: string, pages: Record<string, Slice[]>) {
  const nodes = new Map<string, Node>();
  const edges = new Map<string, Edge>();
  const pending = new Set([root]);
  let partial = false;
  for (const id of pending) {
    const group = pages[id] || [];
    for (const page of group) {
      for (const n of page.nodes) {
        nodes.set(n.id, n);
        pending.add(n.id);
      }
      for (const e of page.edges) edges.set(edgeKey(e), e);
      if (page.truncation_reasons.includes('edge_limit')) partial = true;
    }
    if (group.at(-1)?.next_after) partial = true;
  }
  return {nodes, edges, partial};
}
