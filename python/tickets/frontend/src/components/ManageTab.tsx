import { useState } from 'react';
import { api, errorMessage } from '../api';
import { money, moment, seatList } from '../format';
import type { Activity, EventDetail } from '../types';
import { usePolling } from '../usePolling';
import { Badge, type Tone } from './Badge';

// Each Event method and the scope it runs in
const METHODS: { method: string; scope: string; how: string }[] = [
  {
    method: 'hold',
    scope: 'Concurrent',
    how: 'Many at once. Row locks in Postgres keep two buyers off the same seat.',
  },
  {
    method: 'checkout',
    scope: 'One at a time per hold',
    how: 'Charges the card and issues tickets.',
  },
  {
    method: 'release',
    scope: 'One at a time per hold',
    how: 'The customer gives back a hold.',
  },
  {
    method: 'expire',
    scope: 'One at a time per hold',
    how: "The hold's timer, DELAYED until it fires. Once a hold is bought, it finds nothing to do.",
  },
  {
    method: 'create',
    scope: 'One at a time per event',
    how: "Sets up the seats, and schedules the sale's opening and closing.",
  },
  {
    method: 'open_sale',
    scope: 'One at a time per event',
    how: "Waits its turn in the event's mailbox. DELAYED until a scheduled opening.",
  },
  {
    method: 'close_sale',
    scope: 'One at a time per event',
    how: "Waits its turn in the event's mailbox. DELAYED until a scheduled closing.",
  },
  {
    method: 'cancel',
    scope: 'One at a time per event',
    how: "Waits its turn in the event's mailbox, then refunds every sale.",
  },
  { method: 'refund', scope: 'Fanned out by cancel', how: 'One for each payment.' },
  {
    method: 'void',
    scope: 'Concurrent',
    how: 'Refunds a checkout that may have charged the card but issued no tickets.',
  },
];

const ACTIVITY_TONES: Record<Activity['status'], Tone> = {
  ENQUEUED: 'neutral',
  PENDING: 'amber',
  DELAYED: 'neutral',
};

interface Props {
  event: EventDetail;
  onChanged: () => void;
}

export function ManageTab({ event, onChanged }: Props) {
  const { data: payments, refresh: refreshSales } = usePolling(() => api.sales(event.id), 2000);
  const [busy, setBusy] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [cancelSent, setCancelSent] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  const run = async (name: string, action: () => Promise<unknown>) => {
    setBusy(name);
    setFailed(null);
    try {
      await action();
    } catch (e) {
      setFailed(errorMessage(e, `Couldn't ${name} the event. Please try again.`));
    } finally {
      setBusy(null);
      onChanged();
      refreshSales();
    }
  };

  const status = event.status;
  const cancelling = cancelSent && status !== 'cancelled';
  // Cancelling again refunds the payments that an earlier cancellation couldn't
  const refunding = event.activity.some((a) => a.method === 'cancel' || a.method === 'refund');
  const refundsFailed =
    status === 'cancelled' && !refunding && payments?.some((p) => p.status === 'charged');
  const known = new Set(METHODS.map((m) => m.method));
  const rows = [
    ...METHODS,
    ...[...new Set(event.activity.map((a) => a.method))]
      .filter((m) => !known.has(m))
      .map((method) => ({ method, scope: '', how: '' })),
  ];

  return (
    <div className="manage-tab">
      <section>
        <h3>Sale</h3>
        <div className="actions">
          <button
            className="primary"
            disabled={status !== 'draft' || busy !== null}
            onClick={() => run('open', () => api.open(event.id))}
          >
            {busy === 'open' ? 'Opening…' : 'Open sale'}
          </button>
          <button
            disabled={status !== 'on_sale' || busy !== null}
            onClick={() => run('close', () => api.close(event.id))}
          >
            {busy === 'close' ? 'Closing…' : 'Close sale'}
          </button>
          {!confirming && (
            <button
              disabled={status === 'cancelled' || cancelling || busy !== null}
              onClick={() => setConfirming(true)}
            >
              {cancelling ? 'Cancelling…' : 'Cancel event'}
            </button>
          )}
          {refundsFailed && (
            <button
              disabled={busy !== null}
              onClick={() => run('refund', () => api.cancel(event.id))}
            >
              Retry refunds
            </button>
          )}
        </div>
        {confirming && (
          <div className="confirm" role="alert">
            <p>Cancel this event? Every hold ends and every sale is refunded.</p>
            <div className="actions">
              <button
                className="primary"
                onClick={() => {
                  setConfirming(false);
                  setCancelSent(true);
                  run('cancel', () => api.cancel(event.id));
                }}
              >
                Cancel event
              </button>
              <button onClick={() => setConfirming(false)}>Keep</button>
            </div>
          </div>
        )}
        {failed && (
          <p className="error" role="alert">
            {failed}
          </p>
        )}
        <p className="caption">
          Open, close and cancel run one at a time per event: each waits its turn in the event's
          mailbox queue, so they never overlap. Holds and checkouts don't wait in that queue.
        </p>
      </section>

      <section>
        <h3>In flight</h3>
        <table className="in-flight">
          <thead>
            <tr>
              <th>Method</th>
              <th>Runs</th>
              <th>Now</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ method, scope, how }) => {
              const current = event.activity.filter((a) => a.method === method);
              return (
                <tr key={method} className={current.length > 0 ? 'live' : undefined}>
                  <td>
                    <code>{method}</code>
                  </td>
                  <td>
                    {scope}
                    {how && <span className="how">{how}</span>}
                  </td>
                  <td>
                    {current.length === 0 ? (
                      <span className="none">–</span>
                    ) : (
                      current.map((a) => (
                        <Badge key={a.status} tone={ACTIVITY_TONES[a.status]}>
                          {a.count} {a.status}
                        </Badge>
                      ))
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="caption">
          ENQUEUED waits its turn in a queue, PENDING is running, DELAYED waits for its start
          time.
        </p>
      </section>

      <section>
        <h3>Recent sales</h3>
        {!payments ? (
          <p className="empty">Loading…</p>
        ) : payments.length === 0 ? (
          <p className="empty">No sales yet.</p>
        ) : (
          <table className="sales">
            <thead>
              <tr>
                <th>Customer</th>
                <th>Seats</th>
                <th className="number">Amount</th>
                <th>Status</th>
                <th>Time</th>
              </tr>
            </thead>
            <tbody>
              {payments.map((p) => (
                <tr key={p.id}>
                  <td>{p.customer}</td>
                  <td>{seatList(p.seats)}</td>
                  <td className="number">{money(p.amount_cents)}</td>
                  <td>
                    <Badge tone={p.status === 'charged' ? 'green' : 'red'}>
                      {p.status === 'charged' ? 'Charged' : 'Refunded'}
                    </Badge>
                  </td>
                  <td>
                    {moment(p.created_at)}
                    {p.refunded_at && <span className="how">Refunded {moment(p.refunded_at)}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
