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
  onChanged: () => void;
}

/** Choose seats on the map, or let the box office choose, and reserve them. If there are none
 * left, wait in line for some. */
export function SeatPicker({ event, customer, picked, room, more, onClear, onChanged }: Props) {
  const [count, setCount] = useState(2);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);

  // A request can ask for at most 10 seats
  const most = Math.min(10, room);
  const best = Math.min(count, most);

  // Paying for the seats they have comes first
  const reserveClass = more ? undefined : 'primary';

  const run = async (action: () => Promise<unknown>, problem: string) => {
    setBusy(true);
    setRefusal(null);
    try {
      await action();
    } catch (e) {
      setRefusal(errorMessage(e, problem));
    } finally {
      setBusy(false);
      onChanged();
    }
  };

  const reserve = (body: Omit<NewHold, 'customer'>) =>
    run(async () => {
      await api.hold(event.id, { customer, ...body });
      onClear();
    }, "We couldn't reserve those seats. Please try again.");

  const join = () =>
    run(
      () => api.joinWaitlist(event.id, { customer, count: best }),
      "We couldn't add you to the waitlist. Please try again.",
    );

  const leave = () =>
    run(
      () => api.leaveWaitlist(event.id, customer),
      "We couldn't take you off the waitlist. Please try again.",
    );

  const refused = refusal && (
    <p className="refusal" role="alert">
      {refusal}
    </p>
  );
  const { available, held } = event.counts;
  const allSold = available === 0 && held === 0;
  const mustWait = available === 0 || event.waitlist.length > 0;
  const place = event.waitlist.findIndex((w) => w.customer === customer);
  if (place >= 0) {
    return (
      <section className="seat-picker">
        <h3>You're on the waitlist</h3>
        <p>
          <strong>
            {place === 0
              ? "You're next in line"
              : `${plural(place, 'person is', 'people are')} ahead of you`}
          </strong>{' '}
          for {plural(event.waitlist[place].count, 'seat')}.{' '}
          {allSold
            ? "But every seat has now been sold, so it's unlikely that any will come free."
            : "If any come free, we'll reserve them for you here."}
        </p>
        <button className="link" disabled={busy} onClick={leave}>
          Leave the waitlist
        </button>
        {refused}
      </section>
    );
  }

  if (room === 0) {
    return (
      <p className="hint">
        You have all {event.per_customer_limit} of the seats you can buy for this event.
      </p>
    );
  }

  if (allSold) return <p>Sold out.</p>;

  const stepper = (
    <div className="stepper" role="group" aria-label="How many seats">
      <button aria-label="One fewer" disabled={best <= 1} onClick={() => setCount(best - 1)}>
        −
      </button>
      <output>{plural(best, 'seat')}</output>
      <button aria-label="One more" disabled={best >= most} onClick={() => setCount(best + 1)}>
        +
      </button>
    </div>
  );

  if (mustWait) {
    return (
      <section className="seat-picker">
        <h3>Join the waitlist</h3>
        <p>
          Every seat is taken, but some may come free if their buyers change their minds.
          {event.waitlist.length > 0 &&
            ` ${plural(event.waitlist.length, 'person is', 'people are')} waiting for them.`}
        </p>
        {stepper}
        <button className={reserveClass} disabled={busy} onClick={join}>
          {busy ? 'Joining…' : `Join the waitlist for ${plural(best, 'seat')}`}
        </button>
        {refused}
      </section>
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
          <button className={reserveClass} disabled={busy} onClick={() => reserve({ seats: picked })}>
            {busy
              ? 'Reserving…'
              : `Reserve ${plural(picked.length, 'seat')} for ${money(picked.length * event.price_cents)}`}
          </button>
          <button className="link" onClick={onClear}>
            Clear selection
          </button>
        </>
      ) : (
        <>
          <p>Click seats on the map, or we'll find you the best ones left.</p>
          {stepper}
          <button className={reserveClass} disabled={busy} onClick={() => reserve({ count: best })}>
            {busy ? 'Reserving…' : `Find the best ${best === 1 ? 'seat' : `${best} seats`}`}
          </button>
        </>
      )}
      {refused}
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
