'use client';
import { useEffect, useState } from 'react';
import { Panel, Pages, useAccess, useResource } from '../ops';

type EventRow = {
  id: string;
  event_type: string;
  created_at: string;
  actor_id?: string;
  correlation_id?: string;
  policy_decision?: string;
  safety_decision?: string;
  detail?: Record<string, unknown>;
};
export default function Audit() {
  const { admin } = useAccess();
  const [offset, set] = useState(0);
  const [special, toggle] = useState(false);
  const [query, filter] = useState('');
  const [id, edit] = useState('');
  useEffect(() => {
    const corr = new URLSearchParams(location.search).get('correlation');
    if (corr) {
      edit(corr);
      filter('&correlation_id=' + encodeURIComponent(corr));
    }
  }, []);
  const { data, state, refresh } = useResource<EventRow[]>(
    (special ? 'failure-patterns/audit' : 'audit') + '?limit=25&offset=' + offset + (special ? '' : query),
  );
  return (
    <Panel title="Audit history">
      {admin && (
        <button
          onClick={() => {
            toggle(!special);
            set(0);
            filter('');
            edit('');
          }}
        >
          {special ? 'Operational events' : 'Pattern and access events'}
        </button>
      )}
      {!special && (
        <form
          className="tools"
          onSubmit={(e) => {
            e.preventDefault();
            set(0);
            const fields = new URLSearchParams();
            new FormData(e.currentTarget).forEach((v, k) => {
              if (String(v).trim()) fields.set(k, String(v).trim());
            });
            const next = '&' + fields;
            if (query === next && !offset) refresh();
            filter(next);
          }}
        >
          <label>
            Correlation ID <input name="correlation_id" value={id} onChange={(e) => edit(e.target.value)} />
          </label>
          <label>
            Event type <input name="event_type" placeholder="POLICY_UPDATED" />
          </label>
          <button>Search</button>
        </form>
      )}
      {state}
      {data?.length === 0 && <p>No matching events.</p>}
      {data?.map((row) => (
        <article className="box" key={row.id}>
          <strong>{row.event_type}</strong> · {new Date(row.created_at).toLocaleString()}
          <p>
            Actor {row.actor_id || 'system'}{' '}
            {row.correlation_id && row.correlation_id !== 'None' && ' / ' + row.correlation_id}
          </p>
          {row.policy_decision} {row.safety_decision}
          {['action', 'policy_id', 'api_id', 'source_id', 'target_id', 'active', 'role'].map((k) => {
            const value = row.detail?.[k];
            return ['boolean', 'string'].includes(typeof value) ? (
              <div key={k}>
                {k} · {String(value)}
              </div>
            ) : null;
          })}
        </article>
      ))}
      <Pages offset={offset} set={set} size={25} more={data?.length === 25} />
    </Panel>
  );
}
