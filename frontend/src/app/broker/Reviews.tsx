'use client';
import Link from 'next/link';
import {Pages,useAccess} from '../ops';
import { useEffect,useState } from 'react';
import { scopedFetch } from '@/lib/api';

type Review = {
  id: string; correlation_id: string; status: string; method: string; path: string;
  api_id: string; action: string; changes: {location?:string;field?:string;rename_to?:string}[]; policy: string; source: string;
  requester: string; expires_at: string;
};

export default function Reviews({standalone=false}:{standalone?:boolean}) {
  const {write,review}=useAccess();
  const [offset,set]=useState(0);
  const [status,filter]=useState('PENDING');
  const [note,edit]=useState('');
  useEffect(()=>{if(standalone)run();},[standalone,offset,status]);
  const [items, setItems] = useState<{id: string; correlation_id: string}[]>([]);
  const [active, setActive] = useState<Review>();
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  async function run(path = '', decision?: 'approve' | 'reject') {
    setBusy(true);
    setMessage('');
    try {
      const res = await scopedFetch('/api/v1/approvals' + (path ? '/' + path : '?limit=25&offset='+offset+'&status_filter='+status)
        + (decision ? '/' + decision : ''), decision ? {
          method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({reviewer_note:note})
        } : {});
      const data = await res.json();
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Review unavailable');
      if (decision) {
        setItems(list => list.filter(item => item.id !== path));
        setMessage(decision === 'approve' && active?.source === 'PROMOTION'
          ? 'Approved for operator promotion. No upstream request was sent.'
          : decision === 'approve' ? 'Approved. The requester can now send the correction.' : 'Rejected.');
        setActive(undefined);
      } else if (path) {
        edit('');setActive(data);
      } else {
        setActive(undefined);
        setItems(data);
        if (!data.length) setMessage('No matching reviews.');
      }
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Review unavailable');
    } finally { setBusy(false); }
  }

  return <details open={standalone} style={{marginTop: 24, background: '#1e293b', borderRadius: 12, padding: 20}}>
    <summary style={{cursor: 'pointer'}}>Review pending corrections</summary>
    <p>A separate reviewer decides whether the requester may send one corrected request.</p>
    {standalone && <label>Status <select disabled={busy} value={status} onChange={e=>{filter(e.target.value);set(0);}}>
      {['PENDING','APPROVED','REJECTED'].map(s=><option key={s}>{s}</option>)}</select></label>}
    <button disabled={busy} onClick={() => run()}>Refresh queue</button>
    {items.map(item => <p key={item.id}>
      <button disabled={busy} onClick={() => run(item.id)}>Inspect {item.correlation_id}</button>
    </p>)}
    {standalone && !busy && <Pages offset={offset} set={set} size={25} more={items.length===25}/>}
    {active && <article>
      <h3>{active.method} {active.path.split(/[?#]/)[0]}</h3>
      <p>API {active.api_id} · Requester {active.requester}</p>
      <p>{active.action} · {active.source} · {active.policy}</p>
      <pre style={{overflowX: 'auto'}}>{JSON.stringify(active.changes.map(({field,location,rename_to})=>({field,location,rename_to})), null, 2)}</pre>
      <p>Expires {new Date(active.expires_at).toLocaleString()}</p>
      {active.status} {active.source!=='PROMOTION' && write && active.status==='APPROVED' &&
        <Link href={'/broker?approval='+active.id+'&api='+active.api_id}>Open approved retry</Link>}
      {review && active.status==='PENDING' && <>
      <label>Reviewer note <input value={note} maxLength={1000} onChange={e=>edit(e.target.value)}/></label>
      <button disabled={busy} onClick={() => run(active.id, 'approve')}>Approve correction</button>{' '}
      <button disabled={busy} onClick={() => run(active.id, 'reject')}>Reject</button></>}
    </article>}
    <p role="status">{message}</p>
  </details>;
}
