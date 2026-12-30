'use client';
import dynamic from 'next/dynamic';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { colors, Edge, get, Inspection, ms, Node, Overview, pct, Slice, useData, visible, when } from './data';
import { Flow, History } from './History';
import s from './graph.module.css';

const Canvas = dynamic(() => import('./Canvas'), {ssr: false});
type Hit = {id: string; label: string; node_type: string};
function count(n: number, unit: string) {
  return n + ' ' + unit + (n === 1 ? '' : 's');
}

const isId = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

export default function Explorer() {
  const overview = useData<Overview>('overview');
  const [pages, setPages] = useState<Record<string, Slice[]>>({});
  const [root, setRoot] = useState('');
  const [selected, select] = useState('');
  const [hits, setHits] = useState<Hit[]>([]);
  const [failure, setFailure] = useState('');
  const [min, setMin] = useState(0);
  const [hours, setHours] = useState(0);
  const [trace, open] = useState('');
  const [error, fail] = useState('');
  const [busy, setBusy] = useState(true);
  const active = useRef<AbortController | null>(null);
  const panel = useRef<HTMLElement>(null);
  const graph = useMemo(() => visible(root, pages), [root, pages]);
  const filtered = useMemo(() => {
    const edges = new Map([...graph.edges].filter(([,e]) =>
      (!min || e.confidence >= min) && (!hours || Date.parse(e.created_at) >= Date.now()-hours*3600000)));
    const ids = new Set([root, ...[...edges.values()].flatMap(e => [e.source, e.target])]);
    const nodes = !min && !hours ? graph.nodes : new Map([...graph.nodes].filter(([id]) => ids.has(id)));
    return {nodes, edges};
  }, [graph, min, hours, root]);
  const node = filtered.nodes.get(selected);
  const group = pages[selected];
  const last = group?.at(-1);
  const request = useCallback(async (work: (signal: AbortSignal) => Promise<void>) => {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    fail('');
    setBusy(true);
    try { await work(controller.signal); }
    catch (e) { if (!controller.signal.aborted) fail((e as Error).message); }
    finally { if (!controller.signal.aborted) setBusy(false); }
  }, []);

  const visibleNodes = useRef(graph.nodes);
  visibleNodes.current = graph.nodes;
  const load = useCallback(async (id: string, signal: AbortSignal, reset: boolean, after?: string) => {
    const page = await get<Slice>('neighborhood/' + id + '?max_depth=1&include_evidence=true' +
      (after ? '&after=' + after : ''), signal);
    if (signal.aborted) return;
    id = page.root_id;
    if (reset) {
      setRoot(id); select(id); setPages({[id]: [page]}); setMin(0); setHours(0);
    } else {
      if (visibleNodes.current.size + page.nodes.filter(n => !visibleNodes.current.has(n.id)).length > 500) {
        fail('Canvas limit reached. Collapse a branch or focus on a node to continue.');
        return;
      }
      setPages(old => ({...old, [id]: [...(old[id] || []), page]}));
    }
  }, []);

  function focus(id: string) {
    panel.current?.scrollIntoView({block:'nearest'});
    request(signal => load(id, signal, true));
  }
  useEffect(() => {
    request(async signal => {
      const requested = new URLSearchParams(window.location.search).get('node');
      if (requested && isId.test(requested)) return load(requested,signal,true);
      let roots = await get<Hit[]>('search?node_type=APPLICATION&limit=1', signal);
      if (!roots.length) roots = await get<Hit[]>('search?limit=1', signal);
      if (roots.length && !signal.aborted) await load(roots[0].id, signal, true);
    });
    return () => active.current?.abort();
  }, [load, request]);

  function search(label: string, type: string) {
    setHits([]);
    if (isId.test(label)) return focus(label);
    request(async signal => {
      const params = new URLSearchParams({label, node_type:type, limit:'100'});
      const results = await get<Hit[]>('search?' + params, signal);
      if (signal.aborted) return;
      setHits(results);
      if (results.length) await load(results[0].id, signal, true);
      else fail('No matching nodes. The current graph is unchanged.');
    });
  }

  function collapse() {
    const next = {...pages};
    if (selected === root && node) {
      setPages({[root]: [{...group[0], nodes:[node], edges:[], is_truncated:false,
        truncation_reasons:['collapsed'], next_after:null, frontier_overflow_count:0}]});
    } else {
      delete next[selected];
      const retained = visible(root, next).nodes;
      setPages(Object.fromEntries(Object.entries(next).filter(([id]) => retained.has(id))));
    }
  }
  const collapsedRoot = selected === root && last?.truncation_reasons.includes('collapsed');
  const o = overview.data;
  return <section ref={panel} className={s.explorer}>
    <div className={s.row}><h2>Problem graph</h2><span>Directed relationships · one hop per expansion</span></div>
    {overview.error && <p role="alert">{overview.error}</p>}
    {o && <>
      <div className={s.stats}>{Object.entries({
        'Registered APIs':o.total_apis, 'Catalog endpoints':o.total_endpoints, 'Active patterns':o.total_patterns,
        'New in 24h':o.new_patterns, 'Failed recoveries':o.failed, 'Mean recovery':ms(o.mean_recovery_ms),
        'Blocked proposals':o.blocked, 'Approval required':o.approval_required, 'Without LLM':o.without_llm,
        'Case reuses':o.reuse,
      }).map(([key,value]) => <div key={key}>{key}<b>{value}</b></div>)}</div>
      {!!o.clusters.length && <div className={s.row}><span>Failure clusters</span>
        <button aria-pressed={!failure} onClick={() => {setFailure(''); search('', 'APPLICATION');}}>All</button>
        {o.clusters.map(c => <button key={c.failure_class} aria-pressed={failure === c.failure_class}
          title={c.primary_apis.join(', ')} onClick={() => {setFailure(c.failure_class); search(c.failure_class,'FAILURE_PATTERN');}}>
          {c.failure_class} · {count(c.pattern_count,'pattern')} · {count(c.event_count_24h,'event')} in 24h</button>)}
      </div>}
    </>}
    <form className={s.row} onSubmit={e => {
      e.preventDefault();
      const data = new FormData(e.currentTarget);
      setFailure(''); search(String(data.get('label')).trim(), String(data.get('type')));
    }}>
      <input aria-label="Node label or UUID" name="label" placeholder="Node label or UUID" maxLength={256} />
      <select aria-label="Node type" name="type"><option value="">All node types</option>
        {Object.keys(colors).map(k => <option key={k}>{k}</option>)}</select>
      <button type="submit" disabled={busy}>Find nodes</button>
      <select aria-label="Edge confidence" value={min} onChange={e => {setMin(+e.target.value); select(root);}}>
        <option value="0">Any edge confidence</option><option value=".5">Edge ≥ 50%</option><option value=".8">Edge ≥ 80%</option>
      </select>
      <select aria-label="Relationship age" value={hours} onChange={e => {setHours(+e.target.value); select(root);}}>
        <option value="0">All relationships</option><option value="24">Created in 24h</option><option value="168">Created this week</option>
      </select>
    </form>
    {hits.length > 0 && <div className={s.row}>First {hits.length} matches
      <select aria-label="Search matches" value={root} onChange={e => focus(e.target.value)}>
        {hits.map(h => <option key={h.id} value={h.id}>{h.label} · {h.id.slice(0,8)}</option>)}
      </select></div>}
    {error && <p role="alert">{error}</p>}
    <div className={s.frame}>
      <div className={s.map}>
        <div className={s.row}>
          <b>{count(filtered.nodes.size,'node')} · {count(filtered.edges.size,'edge')}</b>
          {graph.partial && <strong>Partial graph</strong>}
          {busy && <span role="status">Loading…</span>}
          {root && <select value={node?.id || ''} aria-label="Inspect visible node" onChange={e => select(e.target.value)}>
            <option value="">Inspect a node</option>
            {[...filtered.nodes.values()].map(n => <option key={n.id} value={n.id}>{n.label} · {n.id.slice(0,6)}</option>)}
          </select>}
        </div>
        <div className={s.stage}>
          {root ? <Canvas key={root} {...filtered} selected={selected} onSelect={select} />
            : !busy && !error && <p>No graph nodes yet. Import an API or observe a failure in this environment.</p>}
        </div>
        <div className={s.legend}>
          {Object.entries(colors).map(([k,v]) => <span key={k} style={{color:v}}>● {k.replaceAll('_',' ')}</span>)}
          <span>━ Observed · ┄ Inferred · ··· Unverified</span>
        </div>
      </div>
      {node && <aside>
        <button className={s.close} aria-label="Close inspector" onClick={() => select('')}>×</button>
        <strong>Node inspector · {node.type}</strong><h2>{node.label}</h2><small>{node.id}</small>
        <div className={s.row}>
          {(!last || last.next_after || collapsedRoot) && <button disabled={busy} onClick={() =>
            request(signal => load(node.id, signal, !!collapsedRoot, last?.next_after || undefined))}>
            {last?.next_after ? 'Load more' : 'Expand'}</button>}
          {last && last.edges.length > 0 && !collapsedRoot && <button disabled={busy} onClick={collapse}>Collapse</button>}
          {selected !== root && <button onClick={() => focus(node.id)}>Focus here</button>}
        </div>
        {last?.nodes.length === 1 && !last.edges.length && !collapsedRoot && <p>No outgoing relationships.</p>}
        {last?.is_truncated && <p>{last.frontier_overflow_count > 0 && last.frontier_overflow_count + ' more children · '}
          {last.truncation_reasons.map(v => v.replaceAll('_',' ')).join(' · ')}</p>}
        <Inspector key={node.id} node={node} nodes={filtered.nodes} edges={filtered.edges} select={select} open={open} focus={focus} />
      </aside>}
    </div>
    <History key={failure} failure={failure} open={open} focus={focus} />
    {trace && <Flow id={trace} close={() => open('')} />}
  </section>;
}

function Inspector({node, nodes, edges, select, open, focus}: {
  node: Node; nodes: Map<string, Node>; edges: Map<string, Edge>;
  select: (id:string) => void; open: (id:string) => void; focus: (id:string) => void;
}) {
  const {data, error} = useData<Inspection>('inspect/' + node.id);
  if (!data) return <p>{error || 'Loading evidence…'}</p>;
  const max = Math.max(...data.days.map(d => d.count), 1);
  const links = [...edges].filter(([,e]) => [e.source,e.target].includes(node.id));
  return <>
    <p>Created {when(data.created_at)}</p>
    {Object.entries(node.attributes).map(([k,v]) => <p key={k}>{k.replaceAll('_',' ')} · <b>{v}</b></p>)}
    <h3>Failures · 7 days UTC</h3>
    <div className={s.chart}>{data.days.map(d => <div key={d.date} title={d.date}>
      {d.count}<i style={{height: 50*d.count/max}} />{d.date.slice(5)}
    </div>)}</div>
    <h3>Linked cases · latest 10</h3>
    {!data.cases.length && 'None linked'}
    {data.cases.map(c => <article key={c.id}>{c.source} · {c.maturity} · {pct(c.confidence)} · {c.reuse} reuses
      <small>{c.id}</small>{c.node && c.node !== node.id && <button onClick={() => focus(c.node!)}>Inspect case</button>}</article>)}
    <h3>Recent requests</h3>
    {!data.recent.length && 'No linked requests'}
    {data.recent.map(r => <button className={s.line} key={r.correlation_id + r.attempt_number} onClick={() => open(r.correlation_id)}>
      {r.method} {r.http_status || '—'} · {when(r.created_at)} ↗</button>)}
    <h3>Visible relationships · {links.length}</h3>
    {links.map(([key,e]) => {
      const out = e.source === node.id;
      const id = out ? e.target : e.source;
      return <article key={key}>
        <button onClick={() => select(id)}>{out ? '→' : '←'} {nodes.get(id)?.label}</button>
        <p>{e.edge_type} · {e.verification} · {e.origin}</p>
        <small>{e.evidence_count} evidence · {pct(e.confidence)} confidence · weight {e.weight}</small>
      </article>;
    })}
  </>;
}
