import { useCallback, useState } from 'react';
import { ApiError, api, errorMessage } from '../api';
import { Badge, EventBadge, type Tone } from '../components/Badge';
import { SalesBar } from '../components/SalesBar';
import { SeatLegend, SeatMap } from '../components/SeatMap';
import { money, moment, plural, seatList, when } from '../format';
import { links } from '../route';
import type { Activity, Draw, EventDetail } from '../types';
import { usePolling } from '../usePolling';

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
    method: 'enter_draw',
    scope: 'One at a time per event',
    how: "Waits its turn in the event's mailbox, so no entry slips in while the winners are picked. Each entry has its own key in self.state.",
  },
  {
    method: 'end_presale',
    scope: 'One at a time per event',
    how: "Lets everyone buy, not only the draw's winners. DELAYED until the presale is over.",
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
  {
    method: 'join_waitlist',
    scope: 'One at a time per event',
    how: "Waits its turn in the event's mailbox, so two customers never get the same place.",
  },
  {
    method: 'leave_waitlist',
    scope: 'One at a time per event',
    how: "Waits its turn in the event's mailbox.",
  },
  {
    method: 'offer_seats',
    scope: 'One at a time per event',
    how: 'Holds seats that come back for the customers first in line.',
  },
  {
    method: 'send_alerts',
    scope: 'One at a time per event',
    how: "Tells the organizer about a sales milestone. It's in the mailbox so that each is sent once.",
  },
  { method: 'refund', scope: 'Fanned out by cancel', how: 'One for each payment.' },
  {
    method: 'void',
    scope: 'Concurrent',
    how: 'Refunds a checkout that may have charged the card but issued no tickets.',
  },
];

const ACTIVITY_TONES: Record<Activity['status'], Tone> = {
  ENQUEUED: 'lily',
  PENDING: 'cyan',
  DELAYED: 'yellow',
};

function schedule(event: EventDetail) {
  if (event.status === 'draft') {
    return event.opens_at ? `Sale opens ${when(event.opens_at)}` : 'Sale opens by hand';
  }
  if (event.status === 'on_sale') {
    return event.closes_at ? `Sale closes ${when(event.closes_at)}` : 'Sale closes by hand';
  }
  return null;
}

/** One event: its sale, its workflows, its seats and what it has sold */
export function ManageEvent({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { data: event, error, refresh } = usePolling(() => api.event(id), 1000);

  const changed = useCallback(() => {
    refresh();
    onChanged();
  }, [refresh, onChanged]);

  if (error instanceof ApiError && error.status === 404) {
    return <p className="loading">There is no such event.</p>;
  }
  if (!event) return <p className="loading">Loading…</p>;

  const { counts } = event;
  const note = schedule(event);

  return (
    <div className="manage-event">
      <header className="event-head">
        <div>
          <div className="title-line">
            <h1>{event.name}</h1>
            <EventBadge status={event.status} />
          </div>
          <p>
            {event.venue} · {when(event.starts_at)}
          </p>
          <p>
            {money(event.price_cents)} a seat · {counts.available} available · {counts.held} held ·{' '}
            {counts.sold} sold
            {note && <> · {note}</>}
          </p>
          <SalesBar counts={counts} />
        </div>
      </header>
      <div className="event-body">
        <Controls event={event} onChanged={changed} />
      </div>
    </div>
  );
}

interface Props {
  event: EventDetail;
  onChanged: () => void;
}

function Controls({ event, onChanged }: Props) {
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
  const drawIsOpen = status === 'draft' && event.draw?.status === 'open';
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
    <div className="controls">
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
          <button
            disabled={
              !(drawIsOpen || (status === 'on_sale' && event.counts.available > 0)) ||
              busy !== null
            }
            onClick={() => run('fill', () => api.sendCrowd(event.id))}
          >
            Send in a crowd
          </button>
          {!confirming && (
            <button
              className="danger"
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
                className="danger"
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
        <p className="caption">
          {drawIsOpen
            ? "A crowd of buyers enters the presale draw. Open the sale to pick the winners, then send in the crowd's winners to buy."
            : event.draw?.status === 'presale'
              ? "During the presale, only the buyers in the crowd who won the draw can buy."
              : "A crowd of buyers takes every seat that's left. Not all of them pay, so some seats come back within a minute."}
        </p>
      </section>

      <section>
        <h3>The event's state</h3>
        <div className="state">
          <div>
            <h4>Inside the object</h4>
            <p className="caption">
              In <code>self.state</code>. To see these, the app asks the object.
            </p>
            {event.draw && <DrawState draw={event.draw} />}
            <h5>Waitlist</h5>
            {event.waitlist.length === 0 ? (
              <p className="empty">Nobody is waiting.</p>
            ) : (
              <ol className="waitlist">
                {event.waitlist.map((w) => (
                  <li key={w.customer}>
                    <strong>{w.customer}</strong> wants {plural(w.count, 'seat')}
                  </li>
                ))}
              </ol>
            )}
            <h5>Sales alerts</h5>
            {event.alerts.length === 0 ? (
              <p className="empty">None sent yet.</p>
            ) : (
              <ul className="waitlist">
                {event.alerts.map((a) => (
                  <li key={a.percent}>
                    <strong>{a.message}</strong> <span className="how">{moment(a.sent_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <h4>Outside the object</h4>
            <p className="caption">
              The seats, in the box office's own tables. Any SQL can read them.
            </p>
            <SeatMap seats={event.seats} seatsPerRow={event.seats_per_row} overview />
            <SeatLegend looks={['available', 'held', 'sold']} />
          </div>
        </div>
      </section>

      <section>
        <h3>Workflows in progress</h3>
        <p className="caption">
          Each method of this event's durable object runs as a workflow.
          {status === 'on_sale' && (
            <>
              {' '}
              To see them appear,{' '}
              <a href={links.event(event.id)} target="_blank">
                buy some tickets
              </a>{' '}
              in a second window.
            </>
          )}{' '}
          If you crash the app while some are running, they carry on from where they were once
          you start it again.
        </p>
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

function DrawState({ draw }: { draw: Draw }) {
  return (
    <>
      <h5>Presale draw</h5>
      {draw.status === 'open' ? (
        <>
          <p>
            {plural(draw.entrants.length, 'customer')} entered. {draw.places} will win.
          </p>
          <p className="names">{draw.entrants.join(', ')}</p>
        </>
      ) : draw.winners.length === 0 ? (
        <p className="empty">Nobody entered.</p>
      ) : (
        <>
          <p>
            {draw.status === 'presale' && draw.ends_at
              ? `Only the winners can buy until ${moment(draw.ends_at)}.`
              : 'The presale is over.'}{' '}
            {plural(draw.winners.length, 'winner')} of {draw.entrants.length}:
          </p>
          <p className="names">{draw.winners.join(', ')}</p>
        </>
      )}
    </>
  );
}
