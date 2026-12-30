'use client';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { RecoveryCase } from '@/lib/api';
import { Panel, useAccess, useAction, useResource } from '../../ops';

type Case = RecoveryCase & {
  api_id: string;
  version_id: string;
  model_version: string;
  correction?: { type?: string; changes?: { location?: string; field?: string; rename_to?: string }[] };
};
export default function MemoryDetail() {
  const path = 'recovery-memory/' + encodeURIComponent(useParams<{ id: string }>().id);
  const { admin } = useAccess();
  const { data: c, state, refresh } = useResource<Case>(path);
  const { act, busy, notice } = useAction(refresh);
  return (
    <Panel title="Recovery memory detail">
      <Link href="/recovery-memory">All memory</Link>
      {state}
      {notice}
      {c && (
        <article className="box">
          <h2>{c.failure_signature}</h2>
          <p>
            {c.maturity} · {c.source} · {(100 * c.confidence).toFixed(1)}% confidence
          </p>
          <p>
            {c.success_count} successes / {c.failure_count} failures / {c.reuse_count} reuses
          </p>
          <p>
            Created {new Date(c.created_at).toLocaleString()} · Last used{' '}
            {c.last_used_at ? new Date(c.last_used_at).toLocaleString() : 'never'}
          </p>
          {c.api_id && <Link href={'/apis/' + c.api_id}>API {c.api_id}</Link>}{' '}
          {c.version_id && 'Version ' + c.version_id}
          {c.model_provider && (
            <p>
              Model {c.model_provider} {c.model_version}
            </p>
          )}
          <h3>Correction {c.correction?.type}</h3>
          {Array.isArray(c.correction?.changes) &&
            c.correction.changes.map((x, i) => (
              <p key={i}>
                {x.location} / {x.field} {x.rename_to && 'to ' + x.rename_to}
              </p>
            ))}
          {admin && c.maturity !== 'DEPRECATED' && (
            <button
              className="danger"
              disabled={busy}
              onClick={() =>
                act(path + '/deprecate', 'POST', undefined, 'Retire this case from future reuse?')
              }
            >
              Retire case
            </button>
          )}
        </article>
      )}
    </Panel>
  );
}
