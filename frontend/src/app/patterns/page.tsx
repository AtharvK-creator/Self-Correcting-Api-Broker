'use client';
import Link from 'next/link';
import { useState } from 'react';
import { Panel, Pages, useAccess, useAction, useResource } from '../ops';

type Pattern = {
  id: string;
  status: string;
  graph_node_id: string;
  method: string;
  path: string;
  failure_class: string;
  occurrence_count: number;
  api_id: string;
  http_status: number;
  split_header?: string;
};
export default function Patterns() {
  return useAccess().admin ? (
    <Catalog />
  ) : (
    <Panel title="Failure patterns">Administrator access required.</Panel>
  );
}
function Catalog() {
  const [offset, set] = useState(0);
  const [source, select] = useState<Pattern>();
  const { data, state, refresh } = useResource<Pattern[]>('failure-patterns?limit=25&offset=' + offset);
  const { act, busy, notice } = useAction(() => {
    select(undefined);
    refresh();
  });
  return (
    <Panel
      title="Failure patterns"
      info="Select a source, then choose a compatible target or separate observations by header presence."
    >
      {state}
      {notice}
      {source && (
        <form
          className="box tools"
          onSubmit={(e) => {
            e.preventDefault();
            const header_present = String(new FormData(e.currentTarget).get('header')).trim();
            act(
              'failure-patterns/' + source.id + '/split',
              'POST',
              { header_present },
              'Split ' + source.id + ' by presence of ' + header_present + '?',
            );
          }}
        >
          <strong>Source {source.id}</strong>
          <label>
            Header name <input required name="header" placeholder="X-Version" />
          </label>
          <button disabled={busy}>Split</button>
          <button type="button" onClick={() => select(undefined)}>
            Cancel
          </button>
        </form>
      )}
      {data?.length === 0 && <p>No failure patterns.</p>}
      {data?.map((p) => (
        <article className="box" key={p.id}>
          <strong>
            {p.method} {p.path} · {p.http_status} {p.failure_class}
          </strong>
          <p>
            {p.status} · {p.occurrence_count} observations · {p.split_header}
          </p>
          <p>
            API {p.api_id} / Pattern {p.id}
          </p>
          <div className="tools">
            {p.graph_node_id && <Link href={'/graph?node=' + p.graph_node_id}>Graph</Link>}
            {p.status === 'ACTIVE' &&
              (!source ? (
                <button onClick={() => select(p)}>Select source</button>
              ) : (
                source.id !== p.id && (
                  <button
                    disabled={busy || source.api_id !== p.api_id}
                    onClick={() =>
                      act(
                        'failure-patterns/' + source.id + '/merge',
                        'POST',
                        { target_id: p.id },
                        'Merge ' + source.id + ' into ' + p.id + '?',
                      )
                    }
                  >
                    Merge into this pattern
                  </button>
                )
              ))}
          </div>
        </article>
      ))}
      <Pages offset={offset} set={set} size={25} more={data?.length === 25} />
    </Panel>
  );
}
