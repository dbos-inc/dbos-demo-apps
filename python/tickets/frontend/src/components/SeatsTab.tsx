import { useCallback, useMemo, useState } from 'react';
import { api, errorMessage } from '../api';
import { plural, seatList, when } from '../format';
import type { EventDetail, Hold, NewHold } from '../types';
import { SeatLegend, SeatMap } from './SeatMap';

function saleNote(event: EventDetail) {
  switch (event.status) {
    case 'draft':
      return event.opens_at
        ? `The sale opens ${when(event.opens_at)}.`
        : 'The sale is not open yet. Open it from the Manage tab.';
    case 'closed':
      return 'The sale is closed.';
    case 'cancelled':
      return 'This event was cancelled. Its sales are refunded.';
    default:
      return null;
  }
}

interface Props {
  event: EventDetail;
  customer: string;
  onHeld: (hold: Hold) => void;
}

export function SeatsTab({ event, customer, onHeld }: Props) {
  const [selected, setSelected] = useState<string[]>([]);
  const [count, setCount] = useState(2);
  const [holding, setHolding] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [viaMailbox, setViaMailbox] = useState(false);
  const [took, setTook] = useState<string | null>(null);

  const available = useMemo(
    () => new Set(event.seats.filter((s) => s.status === 'available').map((s) => s.id)),
    [event.seats],
  );
  // A selected seat someone else has just taken drops out of the selection
  const picked = useMemo(() => selected.filter((id) => available.has(id)), [selected, available]);

  const mine = event.seats.filter((s) => s.customer === customer && s.status !== 'available').length;
  const room = Math.max(0, event.per_customer_limit - mine);
  const onSale = event.status === 'on_sale';
  const canBuy = onSale && customer !== '' && !holding;
  const bestMax = Math.min(10, room);
  const best = Math.min(count, Math.max(1, bestMax));

  const toggle = useCallback(
    (id: string) => {
      setRefusal(null);
      setNote(null);
      if (picked.includes(id)) {
        setSelected(picked.filter((s) => s !== id));
      } else if (picked.length >= room) {
        setNote(`You can have up to ${plural(event.per_customer_limit, 'seat')} for this event.`);
      } else {
        setSelected([...picked, id]);
      }
    },
    [picked, room, event.per_customer_limit],
  );

  const hold = async (body: Omit<NewHold, 'customer'>) => {
    setHolding(true);
    setRefusal(null);
    setNote(null);
    setTook(null);
    const via = viaMailbox ? 'mailbox' : 'direct';
    const started = performance.now();
    try {
      const created = await api.hold(event.id, { customer, ...body, via });
      const ms = Math.round(performance.now() - started);
      setTook(
        `Held ${seatList(created.seats)} in ${ms} ms` +
          (via === 'mailbox' ? ", after waiting in the event's mailbox." : ', called directly.'),
      );
      setSelected([]);
      onHeld(created);
    } catch (e) {
      setRefusal(errorMessage(e, "Couldn't hold seats. Please try again."));
    } finally {
      setHolding(false);
    }
  };

  const closedNote = saleNote(event);

  return (
    <div className="seats-tab">
      <SeatMap
        seats={event.seats}
        seatsPerRow={event.seats_per_row}
        customer={customer}
        selected={picked}
        canSelect={canBuy}
        onToggle={toggle}
      />
      <SeatLegend />

      {closedNote ? (
        <p className="sale-note">{closedNote}</p>
      ) : !customer ? (
        <p className="sale-note">Enter your name at the top to buy seats.</p>
      ) : (
        <div className="buy">
          <div className="buy-row">
            <span>
              {picked.length > 0
                ? `Selected ${seatList(picked)}`
                : room > 0
                  ? `Pick up to ${plural(room, 'seat')} on the map.`
                  : `You have reached the limit of ${plural(event.per_customer_limit, 'seat')}.`}
            </span>
            <button
              className="primary"
              disabled={!canBuy || picked.length === 0}
              onClick={() => hold({ seats: picked })}
            >
              {holding ? 'Holding…' : 'Hold selected'}
            </button>
            {picked.length > 0 && <button onClick={() => setSelected([])}>Clear</button>}
          </div>
          <div className="buy-row">
            <span>Or let the box office choose:</span>
            <label className="inline">
              Best available
              <select
                value={best}
                disabled={bestMax === 0}
                onChange={(e) => setCount(Number(e.target.value))}
              >
                {Array.from({ length: Math.max(1, bestMax) }, (_, i) => (
                  <option key={i + 1} value={i + 1}>
                    {i + 1}
                  </option>
                ))}
              </select>
            </label>
            <button disabled={!canBuy || bestMax === 0} onClick={() => hold({ count: best })}>
              Hold best {best}
            </button>
          </div>
          <label className="inline mailbox">
            <input
              type="checkbox"
              checked={viaMailbox}
              onChange={(e) => setViaMailbox(e.target.checked)}
            />
            Wait in the event's mailbox, one hold at a time, like a classic actor
          </label>
          {note && <p className="hint">{note}</p>}
          {took && !note && <p className="hint">{took}</p>}
          {refusal && (
            <p className="refusal" role="alert">
              <strong>Refused.</strong> {refusal}
            </p>
          )}
        </div>
      )}
      <p className="caption">
        Holds run concurrently, many at once. Each takes row locks on its seats in Postgres, so
        two buyers can never hold the same seat: the second one is refused. Through the mailbox,
        holds wait in line instead, one at a time per event.
      </p>
    </div>
  );
}
