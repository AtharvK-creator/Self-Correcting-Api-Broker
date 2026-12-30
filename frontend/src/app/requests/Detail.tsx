'use client';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import { Steps, Trace } from '../graph/History';
import { Panel, useResource } from '../ops';
import s from '../graph/graph.module.css';

function Timeline({ id }: { id: string }) {
  const { data, state } = useResource<Trace>('graph/executions/' + id);
  return (
    <div className={s.explorer}>
      {state}
      {data && (
        <div className={s.timeline}>
          <Link href={'/audit?correlation=' + id}>View audit trail</Link>
          <div className={s.columns}><Steps trace={data} /></div>
        </div>
      )}
    </div>
  );
}

export default function Detail({ kind }: { kind: 'requests' | 'recovery' }) {
  const { id } = useParams<{ id: string }>();
  const { data, state } = useResource<{ correlation_id: string; method?: string; attempt_number?: number }>(
    kind + '/' + encodeURIComponent(id),
  );
  return (
    <Panel title={kind === 'recovery' ? 'Recovery detail' : 'Request detail'}>
      <Link href="/requests">All requests</Link>
      {state}
      {data && (
        <>
          <p>
            {data.method && data.method + ' / attempt ' + data.attempt_number + ' / '}Correlation{' '}
            {data.correlation_id}
          </p>
          <Timeline id={data.correlation_id} />
        </>
      )}
    </Panel>
  );
}
