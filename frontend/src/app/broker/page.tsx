/**
 * Broker Console Page — FEAT-040+.
 * Interactive request runner: send API requests through the self-correcting broker.
 */
'use client';
import {useAccess,Panel} from '../ops';
import Reviews from './Reviews';
import Link from 'next/link';
import { scopedFetch } from '@/lib/api';


import { useEffect, useState } from 'react';
import { api, Api } from '@/lib/api';

const methods=['GET','POST','PUT','DELETE','PATCH','HEAD','OPTIONS'];
export default function BrokerConsolePage() {
  const {write,review}=useAccess();
  const [query,setQuery]=useState('{}');
  const [apis, setApis] = useState<Api[]>([]);
  const [selectedApiId, setSelectedApiId] = useState('');
  const [endpointPath, setEndpointPath] = useState('/v1/test');
  const [method, setMethod] = useState('GET');
  const [headersJson, setHeadersJson] = useState('{\n  "Accept": "application/json"\n}');
  const [bodyJson, setBodyJson] = useState('{\n  "customerId": "12345"\n}');
  const [recoveryMode, setRecoveryMode] = useState('auto');

  const [approval, setApproval] = useState('');
  const [correlation, setCorrelation] = useState('');
  const [executing, setExecuting] = useState(false);
  const [response, setResponse] = useState<{status:string;http_status?:number;correlation_id:string;attempt_count:number;recovery_id?:string;message?:string;reconciliation_required:boolean} | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if(!write) return;
    api.apis.list().then(data => {
      setApis(data);
      const q=new URLSearchParams(location.search);
      const found=data.find(a=>a.id===q.get('api'));
      setSelectedApiId(found?.id||data[0]?.id||'');
      if(!data.length) setError('Register or enable an API first.');
      setApproval(q.get('approval')||'');
      const endpoint=q.get('endpoint')||'';
      const verb=q.get('method')||'';
      if(found && /^\/(?!\/)/.test(endpoint) && methods.includes(verb)){
        setEndpointPath(endpoint);setMethod(verb);setBodyJson('{}');
      }
    }).catch(() => setError('Could not load APIs.'));
  }, [write]);

  async function handleExecute(e: React.FormEvent) {
    e.preventDefault();
    setExecuting(true);
    setError(null);
    setResponse(null);

    if(/[{}]/.test(endpointPath)){
      setError('Fill in the endpoint path parameters.');setExecuting(false);return;
    }
    let parsedQuery={};
    let parsedHeaders = {};
    let parsedBody = null;

    try {
      if (headersJson.trim()) parsedHeaders = JSON.parse(headersJson);
      parsedQuery=JSON.parse(query.trim()||'{}');
      if (bodyJson.trim() && !['GET','HEAD'].includes(method)) parsedBody = JSON.parse(bodyJson);
      if([parsedHeaders,parsedQuery,parsedBody??{}].some(v=>!v||Array.isArray(v)||typeof v!=='object')
        || Object.values(parsedHeaders).some(v=>typeof v!=='string')) throw Error();
    } catch (err) {
      setError('Use JSON objects for headers, query and body. Header values must be strings.');
      setExecuting(false);
      return;
    }

    try {
      const correlationId = correlation || crypto.randomUUID();
      setCorrelation(correlationId);
      const target = approval ? '/api/v1/approvals/' + encodeURIComponent(approval) + '/execute' : '/api/v1/broker/execute';
      const res = await scopedFetch(target, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Correlation-ID': correlationId,
        },
        body: JSON.stringify({
          api_id: selectedApiId,
          endpoint_path: endpointPath,
          method,
          headers: parsedHeaders,
          query_params: parsedQuery,
          body: parsedBody,
          recovery_mode: recoveryMode,
        }),
      });

      const data = await res.json();
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request rejected. Check the request fields.');
      if (data.status === 'approval_required') setApproval(data.approval_id);
      const {status,http_status,correlation_id,attempt_count,recovery_id,message}=data;
      setResponse({status,http_status,correlation_id,attempt_count,recovery_id,
        reconciliation_required: data.reconciliation_required === true,
        message: typeof message === "string" ? message : undefined});
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Execution failed');
    } finally {
      setExecuting(false);
    }
  }

  if(!write) return <Panel title="Broker">Developer access required.</Panel>;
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
          <Link href="/dashboard" style={{ color: '#6366f1', textDecoration: 'none', fontWeight: 700 }}>API Broker</Link>
          <span style={{ color: '#475569' }}>/</span>
          <span style={{ fontWeight: 600, color: '#f1f5f9' }}>Broker Console</span>
        </div>
      </header>

      <main style={{ maxWidth: '1100px', margin: '0 auto', padding: '2rem' }}>
        <h1 style={{ fontSize: '1.5rem', fontWeight: 700, marginBottom: '0.5rem', color: '#f1f5f9' }}>
          Interactive Broker Console
        </h1>
        <p style={{ color: '#a2b4cf', fontSize: '0.9rem', marginBottom: '2rem' }}>
          Send one request. The broker can attempt one policy-approved correction when evidence permits.
        </p>

        <form onSubmit={handleExecute} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1.5rem' }}>
          {/* Request Config */}
          <div style={{ background: '#1e293b', border: '1px solid #334155', borderRadius: '12px', padding: '1.5rem', display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            <h2 style={{ fontSize: '1rem', fontWeight: 600, color: '#f1f5f9' }}>Request Configuration</h2>

            <div>
              <label style={{ display: 'block', fontSize: '0.8rem', color: '#94a3b8', marginBottom: '0.25rem' }}>Target Upstream API</label>
              <select
                value={selectedApiId}
                onChange={e => setSelectedApiId(e.target.value)}
                style={{ width: '100%', padding: '0.6rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '6px', color: '#fff' }}
              >
                {apis.map(a => (
                  <option key={a.id} value={a.id}>{a.name} ({a.base_url})</option>
                ))}
              </select>
            </div>

            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <select
                value={method}
                onChange={e => setMethod(e.target.value)}
                style={{ padding: '0.6rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '6px', color: '#6366f1', fontWeight: 700 }}
              >
                {methods.map(m => (
                  <option key={m} value={m}>{m}</option>
                ))}
              </select>
              <input
                type="text"
                aria-label="Endpoint path" value={endpointPath}
                onChange={e => setEndpointPath(e.target.value)}
                placeholder="/v1/endpoint"
                style={{ flex: 1, padding: '0.6rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '6px', color: '#fff', fontFamily: 'monospace' }}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '0.8rem', color: '#94a3b8', marginBottom: '0.25rem' }}>Recovery Mode</label>
              <select
                value={recoveryMode}
                onChange={e => setRecoveryMode(e.target.value)}
                style={{ width: '100%', padding: '0.6rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '6px', color: '#fff' }}
              >
                <option value="auto">auto — Full Graph + Memory + Safety Recovery</option>
                <option value="manual">manual — Policy / Approval Required Only</option>
                <option value="disabled">disabled — Passthrough Only (No Recovery)</option>
              </select>
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '0.8rem', color: '#94a3b8', marginBottom: '0.25rem' }}>Body (JSON)</label>
              <textarea
                rows={5}
                value={bodyJson}
                onChange={e => setBodyJson(e.target.value)}
                style={{ width: '100%', padding: '0.6rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '6px', color: '#4ade80', fontFamily: 'monospace', fontSize: '0.85rem' }}
              />
            </div>

            <label>Headers (JSON)
              <textarea style={{display:'block',width:'100%'}} rows={3} value={headersJson} onChange={e=>setHeadersJson(e.target.value)}/>
            </label>
            <label>Query parameters (JSON)
              <textarea style={{display:'block',width:'100%'}} rows={2} value={query} onChange={e=>setQuery(e.target.value)}/>
            </label>
            <label>Approval ID for a reviewed retry
              <input style={{display: 'block', width: '100%', padding: 8}} value={approval}
                placeholder="Leave blank for an original request" disabled={executing || !!correlation}
                onChange={e => setApproval(e.target.value.trim())} />
            </label>
            {correlation && <small>Request reference {correlation}. Keep this reference if the result is uncertain.</small>}
            {approval && <small>Use the original request fields. Only the approved correction will be sent.</small>}
            <button
              type="submit"
              disabled={executing || !selectedApiId || (!!response && response.status !== "approval_required")}
              style={{ background: 'linear-gradient(135deg, #6366f1, #8b5cf6)', color: '#fff', border: 'none', borderRadius: '6px', padding: '0.75rem', fontWeight: 600, cursor: 'pointer' }}
            >
              {executing ? 'Sending...' : approval ? 'Send approved correction' : 'Execute through broker'}
            </button>

            {(correlation || approval) && <button type="button" disabled={executing} onClick={() => {
              setApproval(''); setCorrelation(''); setResponse(null); setError(null);
            }}>Start a separate request</button>}
            {error && <div style={{ color: '#fca5a5', fontSize: '0.85rem' }}>{error}</div>}
          </div>

          {/* Response Output */}
          <div style={{ background: '#1e293b', border: '1px solid #334155', borderRadius: '12px', padding: '1.5rem' }}>
            <h2 style={{ fontSize: '1rem', fontWeight: 600, color: '#f1f5f9', marginBottom: '1rem' }}>Broker Response</h2>

            {!response && !executing && (
              <div style={{ color: '#a2b4cf', textAlign: 'center', padding: '4rem 0' }}>
                Fill out the configuration and click Execute to see the broker result.
              </div>
            )}

            {executing && (
              <div style={{ color: '#a78bfa', textAlign: 'center', padding: '4rem 0' }}>
                Executing upstream request & processing self-correction pipeline…
              </div>
            )}

            {response && (
              <div>
                <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '1rem' }}>
                  <span style={{
                    background: ['accepted', 'approval_required'].includes(response.status) ? '#eab30822' : response.status === 'success' ? '#22c55e22' : response.status === 'recovered' ? '#6366f122' : '#ef444422',
                    color: ['accepted', 'approval_required'].includes(response.status) ? '#facc15' : response.status === 'success' ? '#4ade80' : response.status === 'recovered' ? '#818cf8' : '#fca5a5',
                    padding: '0.25rem 0.75rem',
                    borderRadius: '9999px',
                    fontWeight: 700,
                    fontSize: '0.8rem',
                  }}>
                    {response.status.toUpperCase()}
                  </span>
                  {response.http_status && (
                    <span style={{ background: '#334155', color: '#fff', padding: '0.25rem 0.5rem', borderRadius: '4px', fontSize: '0.8rem', fontFamily: 'monospace' }}>
                      HTTP {response.http_status}
                    </span>
                  )}
                </div>

                {response.message && <p role="status" style={{overflowWrap:'anywhere'}}>{response.message}</p>}
                {(response.status === 'accepted' || response.reconciliation_required) &&
                  <div role="alert" style={{color:'#fde68a',lineHeight:1.6}}>
                    Do not resubmit this request. Check the upstream record using the correlation ID below.
                    {' '}<Link href="/operations">Open reconciliation</Link>
                  </div>}
                <pre style={{ whiteSpace:'pre-wrap', overflowWrap:'anywhere', background: '#0f172a', padding: '1rem', borderRadius: '8px', color: '#e2e8f0', overflowX: 'auto', fontSize: '0.85rem' }}>
                  Correlation {response.correlation_id} / Attempts {response.attempt_count}
                  {response.recovery_id && <Link href={'/recovery/'+response.recovery_id}> View recovery</Link>}
                  {response.correlation_id && <Link href={'/audit?correlation='+response.correlation_id}> View audit</Link>}
                </pre>
              </div>
            )}
          </div>
        </form>
        {review && <Reviews />}
      </main>
    </div>
  );
}
