'use client';
import {useEffect, useState} from 'react';

type Exchange = {request:{body:object; query:object; method:string;path:string};response:{status:number|string;body:{code:string}}};
type Trace = {scenario:string;trace:Exchange[];failure:string|null;ms:number;status:string;verified:boolean;committed:number;
  candidates:{action:string;confidence:number;score:number;selected:boolean;verified_successes:number;passed:boolean}[]};

function Json({value}:{value:object}) {
  return <pre>{JSON.stringify(value,null,2).split(/("[\w-]+"(?=:)|"[^"]*"|\b\d+\b|true|false)/g)
    .map((t,i)=><span key={i} style={{color:i%2 ? t.startsWith('"') ? '#aabafa':'#66eac6':'#c3cfe5'}}>{t}</span>)}</pre>;
}

export default function TraceView() {
  const [rows,setRows]=useState<Trace[]>([]);
  const [index,setIndex]=useState(0);
  const [message,setMessage]=useState('Local demonstration only');
  useEffect(()=>{
    if(process.env.NEXT_PUBLIC_SCAB_DEMO==='1')
      fetch('/workshop-traces.json',{cache:'no-store'}).then(r=>r.json()).then(setRows)
        .catch(()=>setMessage('Start the local workshop to inspect recorded exchanges.'));
  },[]);
  const row=rows[index];
  if(!row) return <main className="ops">{message}</main>;
  const [first,last]=row.trace;
  const c=row.candidates.find(v=>v.selected);
  const sent=first.request;
  return <main className="ops trace-view">
    <div className="tools"><strong className="eyebrow">Recorded execution · Synthetic workshop</strong>
      <select aria-label="Trace" value={index} onChange={e=>setIndex(Number(e.target.value))}>
        {rows.map((r,i)=><option key={i} value={i}>{String(i+1).padStart(2,'0')} / {r.scenario}</option>)}
      </select></div>
    <h1><span>{sent.method}</span> {sent.path}</h1>
    <p>{row.failure?.replaceAll('_',' ') || 'PENDING'} · {row.trace.length} of 2 calls · {row.ms.toFixed(1)} ms end to end</p>
    <div className="pair">{[first,last].map((v,i)=><article key={i} className="box">
      <h2>{i?'02   /   Correction':'01   /   Original request'}</h2>
      {v ? <><Json value={{query:v.request.query,body:v.request.body}}/>
        <b className={v.response.status===201?'good':'attention'}>{v.response.status} · {v.response.body.code}</b></> :
        <p>{row.status==='accepted'?'Accepted for processing. Reconcile before retry.':'No second dispatch. No eligible correction was selected.'}</p>}
    </article>)}</div>
    <div className="grid">
      <section className="box">Selected action<h2>{c?.action.replaceAll('_',' ') || 'None'}</h2>
        <small>{c?.passed?'Passed safety checks':row.candidates.length+' candidates'}</small></section>
      <section className="box">Prior verified successes<h2>{c?.verified_successes ?? '—'}</h2>
        <small>{c?'Rank score '+c.score.toFixed(3)+' · heuristic':'No selected score'}</small></section>
      <section className="box">Simulator ledger<h2 className={row.verified?'good':'attention'}>{row.verified?'Verified recovery':row.status==='accepted'?'Pending':'No commit'}</h2>
        <small>{row.committed} recorded {row.committed===1?'effect':'effects'}</small></section>
    </div>
  </main>;
}
