'use client';
import { useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { Api } from '@/lib/api';
import { Panel, Pages, useAccess, useAction, useResource } from '../../ops';

type Endpoint = {
  id: string;
  path: string;
  method: string;
  active: boolean;
  idempotent: boolean;
  versions: string[];
  parameters: { name: string; location: string; type: string; required: boolean }[];
};
export default function Catalog() {
  const path = 'apis/' + encodeURIComponent(useParams<{ id: string }>().id);
  const { write } = useAccess();
  const [offset, set] = useState(0);
  const { data: api, state, refresh } = useResource<Api>(path);
  const { act, busy, notice } = useAction(refresh);
  const list = useResource<{ items: Endpoint[]; more: boolean }>(path + '/endpoints?offset=' + offset);
  return (
    <Panel title={api?.name || 'API details'}>
      <Link href="/apis">Registry</Link>
      {state}
      {notice}
      {api && (
        <section className="box">
          <strong>
            {api.base_url} · {api.is_active ? 'Active' : 'Inactive'}
          </strong>
          {write ? (
            <form
              className="tools"
              key={api.id}
              onSubmit={(e) => {
                e.preventDefault();
                act(path, 'PATCH', { description: new FormData(e.currentTarget).get('description') });
              }}
            >
              <label>
                Description <input name="description" defaultValue={api.description || ''} />
              </label>
              <button disabled={busy}>Save description</button>
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  act(
                    path,
                    'PATCH',
                    { is_active: !api.is_active },
                    (api.is_active ? 'Disable ' : 'Enable ') + api.name + '?',
                  )
                }
              >
                {api.is_active ? 'Disable' : 'Enable'}
              </button>
            </form>
          ) : (
            <p>{api.description}</p>
          )}
        </section>
      )}
      <h2>Endpoints</h2>
      {list.state}
      {list.data?.items.length === 0 && <p>No registered endpoints.</p>}
      {list.data?.items.map((ep) => (
        <article className="box" key={ep.id}>
          <strong>
            {ep.method} {ep.path}
          </strong>{' '}
          · {ep.active ? 'Active' : 'Inactive'} · {ep.idempotent ? 'Idempotent' : 'Idempotency unconfirmed'}
          <p>Versions {ep.versions.join(', ') || 'unspecified'}</p>
          {ep.parameters.map((p, i) => (
            <p key={i}>
              {p.location} / {p.name} · {p.type} · {p.required ? 'required' : 'optional'}
            </p>
          ))}
          {api?.is_active && ep.active && write && (
            <Link
              href={{ pathname: '/broker', query: { api: api.id, endpoint: ep.path, method: ep.method } }}
            >
              Open in broker
            </Link>
          )}
        </article>
      ))}
      <Pages offset={offset} set={set} size={50} more={!!list.data?.more} />
    </Panel>
  );
}
