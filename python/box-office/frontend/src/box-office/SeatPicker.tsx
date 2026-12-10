import { useState } from 'react';
import { api, errorMessage } from '../api';
import { money, plural, seatList } from '../format';
import type { EventDetail, NewHold } from '../types';

interface Props {
  event: EventDetail;
  customer: string;
  /** Seats selected on the map */
  picked: string[];
  /** How many more seats the customer may have */
  room: number;
  /** Whether the customer already has seats to pay for */
  more: boolean;
  onClear: () => void;
  onHeld: () => void;
}

/** Choose seats on the map, or let the box office choose, and reserve them */
export function SeatPicker({ event, customer, picked, room, more, onClear, onHeld }: Props) {
  const [count, setCount] = useState(2);
  const [reserving, setReserving] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);

  // A request can ask for at most 10 seats
  const most = Math.min(10, room);
  const best = Math.min(count, most);

  // Paying for the seats they have comes first
  const reserveClass = more ? undefined : 'primary';

  const reserve = async (body: Omit<NewHold, 'customer'>) => {
    setReserving(true);
    setRefusal(null);
    try {
      await api.hold(event.id, { customer, ...body });
      onClear();
    } catch (e) {
      setRefusal(errorMessage(e, "We couldn't reserve those seats. Please try again."));
    } finally {
      setReserving(false);
      onHeld();
    }
  };

  if (room === 0) {
    return (
      <p className="hint">
        You have all {event.per_customer_limit} of the seats you can buy for this event.
      </p>
    );
  }

  return (
    <section className="seat-picker">
      <h3>{more ? 'Add more seats' : 'Choose your seats'}</h3>
      {picked.length > 0 ? (
        <>
          <p>
            <strong>{seatList(picked)}</strong>
          </p>
          <button className={reserveClass} disabled={reserving} onClick={() => reserve({ seats: picked })}>
            {reserving
              ? 'Reserving…'
              : `Reserve ${plural(picked.length, 'seat')} for ${money(picked.length * event.price_cents)}`}
          </button>
          <button className="link" onClick={onClear}>
            Clear selection
          </button>
        </>
      ) : event.counts.available === 0 ? (
        <p>
          {event.counts.held > 0
            ? 'Every seat is taken, but some may come free if their buyers change their minds.'
            : 'Sold out.'}
        </p>
      ) : (
        <>
          <p>Click seats on the map, or we'll find you the best ones left.</p>
          <div className="stepper" role="group" aria-label="How many seats">
            <button aria-label="One fewer" disabled={best <= 1} onClick={() => setCount(best - 1)}>
              −
            </button>
            <output>{plural(best, 'seat')}</output>
            <button aria-label="One more" disabled={best >= most} onClick={() => setCount(best + 1)}>
              +
            </button>
          </div>
          <button className={reserveClass} disabled={reserving} onClick={() => reserve({ count: best })}>
            {reserving ? 'Reserving…' : `Find the best ${best === 1 ? 'seat' : `${best} seats`}`}
          </button>
        </>
      )}
      {refusal && (
        <p className="refusal" role="alert">
          {refusal}
        </p>
      )}
      {!more && (
        <p className="hint">
          We'll keep your seats for {duration(event.hold_seconds)} while you pay.
        </p>
      )}
    </section>
  );
}

const duration = (seconds: number) =>
  seconds % 60 === 0 ? plural(seconds / 60, 'minute') : plural(seconds, 'second');
