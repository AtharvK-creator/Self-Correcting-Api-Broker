/**
 * Evaluation Page — FEAT-043+.
 * Run and compare experimental evaluation baselines (B0-B3 vs P1).
 */
'use client';
import Link from 'next/link';
import { scopedFetch } from '@/lib/api';


import {Pages,useResource,useAccess} from '../ops';
import { useState } from 'react';

export default function EvaluationPage() {
  const {write}=useAccess();
  const [offset,set]=useState(0);
  const {data:runs=[],state,refresh}=useResource<{id:string;name:string;baseline:string;created_at:string;
    status:string;results?:{mode:string;summary:Record<string,number>}}[]>('evaluation/runs?offset='+offset);
  const [baseline, setBaseline] = useState('P1');
  const [name, setName] = useState('Offline scenario simulation');
  const [creating, setCreating] = useState(false);

  const [error, setError] = useState('');

  async function handleCreateAndRun(e: React.FormEvent) {
    e.preventDefault();
    setCreating(true);
    setError('');
    try {
      // 1. Create run
      const createRes = await scopedFetch('/api/v1/evaluation/runs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name,
          baseline,
          scenario_set: 'scenario_lab_v1',
        }),
      });
      if (!createRes.ok) throw new Error('Creation failed');
      const run = await createRes.json();

      // 2. Trigger execution
      const execRes = await scopedFetch(`/api/v1/evaluation/runs/${run.id}/execute`, {
        method: 'POST',
      });
      if (!execRes.ok) throw new Error('Execution failed');
      set(0);
    } catch {
      setError('Simulation failed. Check your access and try again.');
    } finally {
      refresh();setCreating(false);
    }
  }

  return (
    <div style={{ minHeight: '100vh', background: '#0f1117', color: '#e2e8f0', fontFamily: "'Inter', system-ui, sans-serif" }}>
      <header style={{
        borderBottom: '1px solid #1e293b',
        padding: '1rem 2rem',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        background: 'rgba(15,17,23,0.95)',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
          <Link href="/dashboard" style={{ color: '#6366f1', textDecoration: 'none', fontWeight: 700 }}>⚡ API Broker</Link>
          <span style={{ color: '#475569' }}>/</span>
          <span style={{ fontWeight: 600, color: '#f1f5f9' }}>Evaluation Framework</span>
        </div>
      </header>

      <main style={{ maxWidth: '1100px', margin: '0 auto', padding: '2rem' }}>
        <h1 style={{ fontSize: '1.5rem', fontWeight: 700, marginBottom: '0.5rem', color: '#f1f5f9' }}>
          Experimental Evaluation Lab
        </h1>
        <p style={{ color: '#64748b', fontSize: '0.9rem', marginBottom: '2rem' }}>
          Offline simulations use local fixtures. Timings cover component work only. These runs skip graph retrieval, memory, live models and upstream requests.
        </p>

        {/* Experiment trigger */}
        {write && <section style={{
          background: 'linear-gradient(135deg, #1e293b 0%, #0f172a 100%)',
          border: '1px solid #334155',
          borderRadius: '12px',
          padding: '1.5rem',
          marginBottom: '2rem',
        }}>
          <h2 style={{ fontSize: '1rem', fontWeight: 600, color: '#f1f5f9', marginBottom: '1rem' }}>Trigger New Experiment</h2>

          {error && <p role="alert">{error}</p>}
          <form onSubmit={handleCreateAndRun} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '1rem' }}>
            <div>
              <label style={{ display: 'block', fontSize: '0.8rem', color: '#94a3b8', marginBottom: '0.25rem' }}>Run Name</label>
              <input
                type="text"
                value={name}
                onChange={e => setName(e.target.value)}
                style={{ width: '100%', padding: '0.6rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '6px', color: '#fff' }}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '0.8rem', color: '#94a3b8', marginBottom: '0.25rem' }}>Baseline / System</label>
              <select
                value={baseline}
                onChange={e => setBaseline(e.target.value)}
                style={{ width: '100%', padding: '0.6rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '6px', color: '#fff' }}
              >
                <option value="B0">B0 — Ordinary Client (No Recovery)</option>
                <option value="B1">B1 — Single retry</option>
                <option value="B2">B2 — Rule-Based Mappings Only</option>
                <option value="B3">B3 — Mock proposals with safety checks</option>
                <option value="P1">P1 — Rules and mock fallback with safety checks</option>
              </select>
            </div>

            <div style={{ display: 'flex', alignItems: 'flex-end' }}>
              <button
                type="submit"
                disabled={creating}
                style={{ width: '100%', background: 'linear-gradient(135deg, #6366f1, #8b5cf6)', color: '#fff', border: 'none', borderRadius: '6px', padding: '0.6rem', fontWeight: 600, cursor: 'pointer' }}
              >
                {creating ? 'Running Scenario Lab…' : '🚀 Run Simulation'}
              </button>
            </div>
          </form>
        </section>}

        {/* Results */}
        <section>
          <h2 style={{ fontSize: '1rem', fontWeight: 600, color: '#f1f5f9', marginBottom: '1rem' }}>Experiment Results</h2>

          {state}{!state && runs.length === 0 ? (
            <div style={{ color: '#64748b', background: '#1e293b55', padding: '3rem', textAlign: 'center', borderRadius: '8px' }}>
              No evaluation runs completed yet.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
              {runs.map(run => (
                <div key={run.id} style={{ background: '#1e293b', border: '1px solid #334155', borderRadius: '12px', padding: '1.5rem' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '1rem' }}>
                    <span style={{ color: '#f1f5f9', fontWeight: 700 }}>{run.baseline} / {run.name || run.id} / {new Date(run.created_at).toLocaleString()}</span>
                    <span style={{ color: '#4ade80', fontSize: '0.85rem', fontWeight: 600 }}>{run.status}</span>
                  </div>
                  <p>{run.results?.mode === 'offline_simulation' ? 'Offline simulation'
                    : run.results?.mode === 'provider_proposals_only' ? 'Provider proposals only, no upstream execution'
                    : run.results ? 'Legacy result with unverified measurement method' : 'No results yet'}</p>
                  <div style={{whiteSpace:'pre-wrap'}}>{Object.entries(run.results?.summary||{}).map(([key,value])=>
                    <div key={key}>{key.replaceAll('_',' ')} / {value}</div>)}</div>
                </div>
              ))}
            </div>
          )}
        </section>
      <div className="ops"><Pages offset={offset} set={set} size={20} more={runs.length===20}/></div></main>
    </div>
  );
}
