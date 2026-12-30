'use client';
import Link from 'next/link';
import { useResource } from '../ops';

type Stats = Record<
  | 'originals'
  | 'first_success'
  | 'first_failed'
  | 'pending'
  | 'dispatches'
  | 'recoveries'
  | 'resolved'
  | 'recovered'
  | 'deterministic'
  | 'model_selected'
  | 'escalated'
  | 'reviews'
  | 'expired'
  | 'uncertain'
  | 'unsafe'
  | 'rejected',
  number
>;
const rate = (n: number, d: number) => (d ? ((100 * n) / d).toFixed(1) + '%' : '—');

export default function Operations() {
  const { data: s, state, time, refresh } = useResource<Stats>('analytics/operations', 30000);
  if (!s) return <>{state}</>;
  const cards = [
    ['Requests', s.originals, s.first_failed + ' original failures · ' + s.pending + ' pending across attempts'],
    [
      'First-attempt success',
      rate(s.first_success, s.originals),
      s.first_success + ' successful originals',
    ],
    [
      'Recovery rate',
      rate(s.recovered, s.resolved),
      s.recovered + ' of ' + s.resolved + ' resolved attempts',
    ],
    [
      'Average attempts',
      s.originals ? (s.dispatches / s.originals).toFixed(2) : '—',
      s.dispatches + ' recorded upstream calls',
    ],
    ['Deterministic recovery', rate(s.deterministic, s.resolved), s.deterministic + ' deterministic wins'],
    [
      'Model recovery',
      rate(s.model_selected, s.resolved),
      s.model_selected + ' wins with a model proposal',
    ],
    [
      'Model escalation',
      rate(s.escalated, s.recoveries),
      s.escalated + ' of ' + s.recoveries + ' recovery attempts',
    ],
    ['Rejected candidates', s.rejected, s.unsafe + ' failed safety checks (counts may overlap)'],
    ['Pending reviews', s.reviews, 'Unexpired approvals'],
  ];
  return (
    <section aria-label="Operational metrics">
      <div className="tools">
        <h2>Request outcomes</h2>
        <small>All time · Updated {time}</small>
        <button onClick={refresh}>Refresh</button>
      </div>
      {state}
      {!s.originals && (
        <p>
          No requests in this environment yet. <Link href="/apis">View APIs</Link>
        </p>
      )}
      <Link href="/operations">Review pending and uncertain operations</Link>
      {!!(s.uncertain + s.expired) && (
        <p role="alert">
          {s.uncertain} uncertain dispatches and {s.expired} expired operations need review.
        </p>
      )}
      <div className="grid outcomes">
        {cards.map(([name, value, detail]) => (
          <article key={name} className="box">
            {name}
            <div className="metric">{value}</div>
            <small>{detail}</small>
          </article>
        ))}
      </div>
      <small>
        Recovery rates use completed decisions, including failures and rejections. Pending and interrupted
        attempts are excluded. A dash means there is no denominator.
      </small>
    </section>
  );
}
