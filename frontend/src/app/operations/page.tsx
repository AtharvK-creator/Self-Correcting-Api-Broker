'use client';
import { useState } from 'react';
import { Pages, Panel, useAccess, useAction, useResource } from '../ops';

type Item = {
  id: string;
  correlation_id: string;
  api_id?: string;
  state: 'pending' | 'uncertain' | 'expired';
  attempt: number;
  created_at: string;
  pollable: boolean;
};

export default function Operations() {
  const [offset, set] = useState(0);
  const { review } = useAccess();
  const { data, refresh, state } = useResource<Item[]>(`operations?offset=${offset}&limit=21`, 30000);
  const { act, busy, notice } = useAction(refresh);
  return (
    <Panel title="Reconciliation" info="Check the upstream record before confirming an outcome. These decisions never resend a write or train recovery memory.">
      <div className="tools">
        <button onClick={refresh}>Refresh</button>
        {notice}
      </div>
      {state}
      {data?.length === 0 && <p>No open operations on this page.</p>}
      {data?.slice(0, 20).map((item) => (
        <article key={item.id} className="box">
          <h2>{item.attempt === 1 ? 'Original' : 'Correction'} · {item.state}</h2>
          <p>{new Date(item.created_at).toLocaleString()} · API {item.api_id || 'unavailable'}</p>
          <p>Correlation <code>{item.correlation_id}</code></p>
          {review && item.pollable && (
            <button disabled={busy} onClick={() => act('operations/' + item.id + '/poll', 'POST', undefined,
              'Send a status GET to the configured upstream?')}>Check status</button>
          )}
          {review && (
            <form className="tools" onSubmit={async (event) => {
              event.preventDefault();
              const fields = Object.fromEntries(new FormData(event.currentTarget));
              await act('operations/' + item.id + '/resolve', 'POST', fields,
                'Record ' + fields.outcome + ' for ' + item.correlation_id + '?');
            }}>
              <label>Outcome <select name="outcome">
                <option value="unresolved">Still unresolved</option>
                <option value="confirmed_success">Confirmed success</option>
                <option value="confirmed_failure">Confirmed failure</option>
              </select></label>
              <label>Evidence reference (UUID) <input name="evidence" required maxLength={36} /></label>
              <button disabled={busy}>Record review</button>
            </form>
          )}
        </article>
      ))}
      <Pages offset={offset} set={set} size={20} more={(data?.length || 0) > 20} />
    </Panel>
  );
}
