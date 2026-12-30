'use client';
import Link from 'next/link';
import { Panel, useResource } from '../ops';
type Settings = {
  provider: string;
  llm_enabled: boolean;
  confidence_threshold: number;
  minimum_evidence: number;
  dispatches: number;
  recoveries: number;
  model_calls: number;
  approval_seconds: number;
  timeout_seconds: number;
  tls_verified: boolean;
  embeddings?: { nodes: number; stale: number; spaces: number; latest?: string };
};
export default function SettingsPage() {
  const { data: s, state, refresh, time } = useResource<Settings>('settings');
  return (
    <Panel
      title="Environment settings"
      info="Runtime limits come from the deployment configuration. Changes to recovery rules take effect through Policies."
    >
      <div className="tools">
        <Link href="/policies">View policies</Link>
        <button onClick={refresh}>Refresh</button>
        {time}
      </div>
      {state}
      {s && (
        <>
          <div className="grid">
            {[
              ['Upstream dispatches', s.dispatches + ' per minute'],
              ['Recovery attempts', s.recoveries + ' per minute'],
              ['Model calls', s.model_calls + ' per minute'],
              ['Configured provider', s.llm_enabled ? s.provider : 'Disabled'],
              ['Confidence threshold', Math.round(s.confidence_threshold * 100) + '%'],
              ['Minimum evidence', s.minimum_evidence],
              ['Review expires after', s.approval_seconds + ' seconds'],
              ['Upstream timeout', s.timeout_seconds + ' seconds'],
              ['TLS verification', s.tls_verified ? 'Enabled' : 'Disabled'],
            ].map(([k, v]) => (
              <div className="box" key={k}>
                {k}
                <h2>{v}</h2>
              </div>
            ))}
          </div>
          <section className="box">
            <h2>Embedding freshness</h2>
            {s.embeddings ? (
              <p>
                {s.embeddings.nodes} nodes · {s.embeddings.stale} stale · {s.embeddings.spaces} active
                spaces
                <small>
                  {s.embeddings.latest
                    ? 'Last generated ' + new Date(s.embeddings.latest).toLocaleString()
                    : 'No vectors generated yet'}
                </small>
              </p>
            ) : (
              <p>Freshness tracking requires migration 0007. Deterministic retrieval remains available.</p>
            )}
          </section>
        </>
      )}
    </Panel>
  );
}
