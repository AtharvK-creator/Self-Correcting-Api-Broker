/**
 * Dashboard page — FEAT-040.
 * Displays system health, analytics, recent APIs, and recovery memory.
 */
'use client';
import Link from 'next/link';
import {useAccess} from '../ops';
import Operations from './Operations';
import Explorer from '../graph/Explorer';


import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

interface HealthData {
  status: string;
  uptime_seconds: number;
  version: string;
}

function StatusBadge({ status }: { status: string }) {
  const colors: Record<string, string> = {
    ok: '#22c55e',
    ready: '#22c55e',
    degraded: '#f59e0b',
    error: '#ef4444',
  };
  return (
    <span style={{
      background: colors[status] || '#6366f1',
      color: '#fff',
      borderRadius: '9999px',
      padding: '0.2rem 0.75rem',
      fontSize: '0.75rem',
      fontWeight: 600,
    }}>
      {status.toUpperCase()}
    </span>
  );
}

export default function DashboardPage() {
  const {write}=useAccess();
  const [health, setHealth] = useState<HealthData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function fetchData() {
      try {
        const h = await api.health.live();
        setHealth(h);
        setError(null);
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Failed to load data');
      } finally {
        setLoading(false);
      }
    }
    fetchData();
    const interval = setInterval(fetchData, 15000);
    return () => clearInterval(interval);
  }, []);

  return (
    <div style={{ minHeight: '100vh', background: '#0f1117', color: '#e2e8f0', fontFamily: "'Inter', system-ui, sans-serif" }}>
      <main style={{ maxWidth: '1440px', margin: '0 auto', padding: '2rem' }}>
        <div style={{ marginBottom: '2rem' }}>
          <div className="tools">{health && <StatusBadge status={health.status} />}<h1 style={{ fontSize: '1.75rem', fontWeight: 700, color: '#f1f5f9', marginBottom: '0.5rem' }}>
            Operations overview
          </h1></div>
          <p style={{ color: '#a2b4cf', fontSize: '0.9rem' }}>
            Self-Correcting API Broker
            {health && ` · v${health.version} · uptime ${Math.floor(health.uptime_seconds / 60)}m`}
          </p>
        </div>

        {loading && (
          <div style={{ color: '#a2b4cf', padding: '2rem 0' }}>Loading metrics…</div>
        )}

        {error && (
          <div style={{
            background: '#1e0a0a', border: '1px solid #7f1d1d',
            borderRadius: '8px', padding: '1rem', marginBottom: '1.5rem', color: '#fca5a5',
          }}>
            ⚠ {error} — Is the backend running?
          </div>
        )}

        <div className="ops" style={{padding:0}}><Operations /></div>
        <Explorer />

        {/* Quick links */}
        <section>
          <h2 style={{ fontSize: '0.875rem', color: '#a2b4cf', textTransform: 'uppercase', letterSpacing: '0.1em', marginBottom: '1rem' }}>
            Quick Access
          </h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: '1rem' }}>
            {[
              { href: '/apis', icon: '🔌', label: 'API Registry', desc: 'Register and manage upstream APIs' },
              { href: '/recovery-memory', icon: '🧠', label: 'Recovery Memory', desc: 'Validated correction knowledge base' },
              { href: '/graph', icon: '🕸', label: 'Graph Explorer', desc: 'Contextual failure graph nodes' },
              { href: '/evaluation', icon: '📊', label: 'Evaluation', desc: 'Baseline comparison experiments' },
              { href: '/broker', icon: '⚡', label: 'Broker Console', desc: 'Execute and test API calls' },
            ].filter(link=>write || link.href!=='/broker').map(({ href, icon, label, desc }) => (
              <Link key={href} href={href} style={{
                background: 'linear-gradient(135deg, #1e293b 0%, #0f172a 100%)',
                border: '1px solid #334155',
                borderRadius: '12px',
                padding: '1.25rem',
                textDecoration: 'none',
                display: 'block',
                transition: 'border-color 0.2s, transform 0.2s',
              }}
                onMouseEnter={e => {
                  (e.currentTarget as HTMLElement).style.borderColor = '#6366f1';
                  (e.currentTarget as HTMLElement).style.transform = 'translateY(-2px)';
                }}
                onMouseLeave={e => {
                  (e.currentTarget as HTMLElement).style.borderColor = '#334155';
                  (e.currentTarget as HTMLElement).style.transform = 'translateY(0)';
                }}
              >
                <div style={{ fontSize: '1.5rem', marginBottom: '0.5rem' }}>{icon}</div>
                <div style={{ color: '#f1f5f9', fontWeight: 600, marginBottom: '0.25rem' }}>{label}</div>
                <div style={{ color: '#a2b4cf', fontSize: '0.8rem' }}>{desc}</div>
              </Link>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
