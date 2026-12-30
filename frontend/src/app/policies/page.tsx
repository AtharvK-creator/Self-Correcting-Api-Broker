'use client';
import { Panel, useAccess, useAction, useResource } from '../ops';

type Policy = { id: string; action_type: string; tier: string; description: string; is_active: boolean };
export default function Policies() {
  const { admin } = useAccess();
  const { data, state, refresh } = useResource<Policy[]>('policies?active_only=false');
  const { act, busy, notice } = useAction(refresh);
  function editor(p?: Policy) {
    const path = p ? 'policies/' + p.id : 'policies';
    return (
      <form
        className="box tools"
        key={p ? JSON.stringify(p) : 'new'}
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const fields = Object.fromEntries(new FormData(form));
          if (
            (await act(
              path,
              p ? 'PATCH' : 'POST',
              fields,
              'Save policy for ' + (p?.action_type || fields.action_type) + ' at ' + fields.tier + '?',
            )) &&
            !p
          )
            form.reset();
        }}
      >
        {p ? (
          <strong>
            {p.action_type} · {p.is_active ? 'Active' : 'Inactive'}
          </strong>
        ) : (
          <label>
            New action{' '}
            <input
              name="action_type"
              required
              pattern="[a-z][a-z0-9_]{0,63}"
              placeholder="parameter_rename"
            />
          </label>
        )}
        <label>
          Tier{' '}
          <select name="tier" defaultValue={p?.tier || 'APPROVAL_REQUIRED'} disabled={!admin}>
            {['NEVER_AUTOMATIC', 'APPROVAL_REQUIRED', 'AUTO_ELIGIBLE'].map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        </label>
        <label>
          Description{' '}
          <input name="description" readOnly={!admin} maxLength={500} defaultValue={p?.description || ''} />
        </label>
        {admin && (
          <>
            <button className="primary" disabled={busy}>
              {p ? 'Save' : 'Create policy'}
            </button>
            {p && (
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  act(
                    path,
                    p.is_active ? 'DELETE' : 'PATCH',
                    p.is_active ? undefined : { is_active: true },
                    (p.is_active ? 'Deactivate ' : 'Reactivate ') + p.action_type + '?',
                  )
                }
              >
                {p.is_active ? 'Deactivate' : 'Reactivate'}
              </button>
            )}
          </>
        )}
      </form>
    );
  }
  return (
    <Panel
      title="Recovery policies"
      info="Permanent prohibitions and safety checks still apply to auto-eligible actions."
    >
      {state}
      <div className="action-feedback">{notice}</div>
      {admin && editor()}
      {data?.map((p) => editor(p))}
      {!data?.length && data && <p>No policies configured.</p>}
    </Panel>
  );
}
