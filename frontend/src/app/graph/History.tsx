import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { ms, pct, useData, when } from './data';
import s from './graph.module.css';

type Row = {
  request_id: string; correlation_id: string; method: string; name?: string; http_status?: number;
  failure_class?: string; outcome?: string; created_at: string; upstream_latency_ms: number | null;
  graph_node_id?: string; is_success: boolean | null;
};
export type Trace = {
  correlation_id: string; broker_mode?: string; truncated: boolean;
  requests: { id: string; number: number; verification?: string; method: string; status?: number; success: boolean | null;
    latency: number | null; created_at: string; failure?: string; node?:string; pattern?: string }[];
  model?: {provider:string; name:string; successful:boolean; tokens:number; cost?:number};
  attempt?: { id:string; deterministic?: boolean; outcome?: string; llm: boolean; started: string; completed?: string; case?: string; maturity?: string };
  candidates: { id: string; action: string; confidence: number; policy?: string; source: string;
    signals?: Record<string, number>; edits?: {location:string;field:string;target?:string}[]; passed?:string[]; selected: boolean; rank: number | null; executed: boolean; safety: boolean | null; blocked: string[]; approval?: string }[];
  audit: { id: string; event: string; created_at: string }[];
};

export function History({ open, focus, failure }: {
  open: (id: string) => void; focus: (id: string) => void; failure: string;
}) {
  const [filters, set] = useState('offset=0');
  const query = new URLSearchParams(filters);
  if (failure) query.set('failure_class', failure);
  const offset = Number(query.get('offset') || 0);
  const {data, error} = useData<{items: Row[]; more: boolean}>('executions?' + query);
  function page(n: number) {
    query.set('offset', String(n));
    query.delete('failure_class');
    set(query.toString());
  }
  return <section className={s.history}>
    <h2>Execution &amp; correction history</h2>
    <form className={s.row} onSubmit={e => {
      e.preventDefault();
      const params = new URLSearchParams();
      new FormData(e.currentTarget).forEach((v,k) => params.set(k, String(v)));
      set(params.toString());
    }}>
      <input name="q" maxLength={128} aria-label="Search history" placeholder="API, action, outcome, correlation or pattern ID" />
      <select name="hours" aria-label="Execution period"><option value="0">All time</option>
        <option value="24">Past 24 hours</option><option value="168">Past week</option><option value="720">Past month</option></select>
      <select name="confidence" aria-label="Candidate confidence"><option value="0">Any confidence</option>
        <option value=".5">Candidate ≥ 50%</option><option value=".8">Candidate ≥ 80%</option></select>
      <label><input name="corrections" type="checkbox" value="true" /> Recovery attempts only</label>
      <button>Search history</button>
    </form>
    {failure && <p>Filtered by {failure}</p>}
    {error || (!data ? 'Loading history…' : !data.items.length && 'No executions match this view.')}
    {!!data?.items.length && <div className={s.scroll}><table><thead><tr>
      {['Execution', 'API', 'Original result', 'Initial latency', 'Recovery', 'Trace'].map(h => <th key={h}>{h}</th>)}
    </tr></thead><tbody>{data.items.map(r => <tr key={r.correlation_id}>
      <td><Link className="workspace-link" href={'/requests/'+r.request_id}>{when(r.created_at)}</Link><small>{r.correlation_id}</small></td>
      <td>{r.method} · {r.name || 'Unknown'}</td>
      <td>{r.http_status || '—'} {r.graph_node_id ? <button onClick={() => focus(r.graph_node_id!)}>{r.failure_class}</button>
        : r.failure_class || (r.is_success ? 'Success' : '—')}</td>
      <td>{ms(r.upstream_latency_ms)}</td><td>{r.outcome || '—'}</td>
      <td><button onClick={() => open(r.correlation_id)}>View flow</button></td>
    </tr>)}</tbody></table></div>}
    {(offset > 0 || data?.more) && <div className={s.row}><button disabled={!offset} onClick={() => page(offset-20)}>Previous</button>
      Page {offset/20+1}<button disabled={!data?.more} onClick={() => page(offset+20)}>Next</button></div>}
  </section>;
}

export function Flow({id, close}: {id: string; close: () => void}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const {data, error} = useData<Trace>('executions/' + id);
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return <dialog className={s.flow} ref={dialog} aria-label="Execution flow" onCancel={close}>
    <button style={{float:'right'}} onClick={close}>Close</button>
    <h2>Execution flow</h2><small>{id}</small>
    {error || (data ? <Steps trace={data} /> : 'Loading trace…')}
  </dialog>;
}

export function Steps({trace}: {trace: Trace}) {
  const {requests, candidates, attempt, audit, broker_mode} = trace;
  const [first, retry] = requests;
  const has = (event: string) => audit.some(a => a.event === event);
  const skipped = first.success || broker_mode === 'disabled' || has('FAILURE_NOT_RECOVERABLE');
  const unknown = 'Not recorded';
  const absent = skipped ? 'Skipped' : unknown;
  const max = Math.max(1, ...requests.map(r => r.latency || 0));
  const selected = candidates.find(c => c.selected);
  const required = has('APPROVAL_REQUIRED') || candidates.some(c => c.approval);
  const stages = [
    ['Request', first.method + ' · ' + when(first.created_at)],
    ['Normalization & validation', broker_mode ? 'Completed · recovery mode ' + broker_mode : unknown],
    ['Initial upstream', first.status || (first.success === false ? 'Failed without HTTP response' : unknown)],
    ['Classification', first.failure || (first.success ? 'Skipped' : unknown)],
    ['Memory lookup', has('MEMORY_HIT') ? 'Match found' : has('MEMORY_MISS') ? 'No match' : absent],
    ['Deterministic evidence', attempt?.deterministic == null ? absent : attempt.deterministic ? 'Sufficient' : 'Insufficient'],
    ['Model invocation', attempt ? (attempt.llm ? 'Invoked' : 'Skipped') : absent],
    ['Safety & policy', required ? 'Approval required for a proposal' : has('CANDIDATE_REJECTED') ? 'Proposal rejected'
      : candidates.some(c => c.safety) ? 'Passed' : absent],
    ['Recovery decision', selected ? selected.action + (selected.rank != null ? ' · highest ranked eligible proposal' : '')
      : attempt?.completed ? 'No selection recorded' : absent],
    ['Corrected execution', retry ? (retry.success == null ? unknown : retry.success ? 'Succeeded' : 'Failed') : attempt?.completed && !selected ? 'Skipped' : absent],
    ['Result', attempt?.outcome || (first.success ? 'Success' : first.failure ? 'Failure' : unknown)],
    ['Verification', (retry || first).verification || absent],
    ['Case maturity', attempt?.case ? (attempt.maturity || unknown) + ' · current case status' : absent],
    ['Recovery memory', attempt?.case ? attempt.case : absent],
  ];
  return <>
    {trace.truncated && <p>Partial trace · showing up to 50 candidates and 100 audit entries.</p>}
    <ol>{stages.map(([name, state]) => <li key={name}><b>{name}</b><span>{state}</span></li>)}</ol>
    <div><h3>Upstream latency</h3>
    {requests.map(r => <div key={r.id}>Attempt {r.number} · {r.status || 'No status'} · {ms(r.latency)}
      {r.latency != null && <div className={s.bar} style={{width: pct(r.latency/max), background:r.success ? '#6de2ad' : '#ff987c'}} />}
      {r.pattern && <small>{r.failure} / pattern {r.pattern} {r.node && <Link className="workspace-link" href={'/graph?node='+r.node}>Graph evidence</Link>}</small>}</div>)}
    {attempt?.completed && <p>Recovery duration {ms(Date.parse(attempt.completed)-Date.parse(attempt.started))}</p>}
    {attempt && <p><Link className="workspace-link" href={'/recovery/'+attempt.id}>Recovery detail</Link></p>}
    {trace.model && <p>Provider {trace.model.provider} / {trace.model.name} / {trace.model.successful?'Completed':'Unavailable'} / {trace.model.tokens} tokens / {trace.model.cost==null?'Cost unavailable':'USD '+trace.model.cost}</p>}
    {attempt?.llm && attempt.deterministic===false && <p>Escalated because deterministic evidence was insufficient.</p>}
    {attempt?.case && <Link className="workspace-link" href={'/recovery-memory/'+attempt.case}>Inspect recovery knowledge</Link>}
    <h3>Correction proposals · {candidates.length}</h3>
    {candidates.map(c => <article key={c.id}>
      <b>{c.action} · {c.selected ? 'Selected' : 'Not selected'}</b>
      <p>{c.source} · {pct(c.confidence)} confidence · rank score {c.rank?.toFixed(3) ?? '—'}</p>
      {c.edits?.map((e,i)=><p key={i}>{e.location} / {e.field} {e.target ? 'to '+e.target : c.action==='normalize_field_type' ? 'to integer' : '(remove)'}</p>)}
      {!!c.passed?.length && <small>Passed checks / {c.passed.join(', ')}</small>}
      {c.signals && <small>{Object.entries(c.signals).map(([key, value]) =>
        key.replace(/_/g, ' ') + ' ' + pct(value)).join(' / ')}</small>}
      <p>{c.policy || unknown} · Safety {c.safety === null ? unknown : c.safety ? 'passed' : 'blocked'}
        {c.blocked.length > 0 && ' · ' + c.blocked.join(', ')} · {c.executed ? 'Executed' : 'Not executed'}</p>
      {c.approval && <p>Approval · {c.approval}</p>}
      <small>{c.id}</small>
    </article>)}
    </div><section><h3>Audit references · {audit.length}</h3>
    {audit.map(a => <p key={a.id}>{when(a.created_at)} · {a.event}<small>{a.id}</small></p>)}
  </section></>;
}
