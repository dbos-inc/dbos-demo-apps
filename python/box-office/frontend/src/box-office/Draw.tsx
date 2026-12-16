import { useState } from 'react';
import { api, errorMessage } from '../api';
import { clock, duration, plural, when } from '../format';
import type { Draw, EventDetail } from '../types';
import { useNow } from '../useNow';

interface EntryProps {
  event: EventDetail;
  draw: Draw;
  customer: string;
  onChanged: () => void;
}

/** Before the sale opens: enter the draw for a chance to buy before everyone else */
export function DrawEntry({ event, draw, customer, onChanged }: EntryProps) {
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);

  const enter = async () => {
    setBusy(true);
    setRefusal(null);
    try {
      await api.enterDraw(event.id, customer);
    } catch (e) {
      setRefusal(errorMessage(e, "We couldn't enter you in the draw. Please try again."));
    } finally {
      setBusy(false);
      onChanged();
    }
  };

  const entered = draw.entrants.includes(customer);
  const others = draw.entrants.length - (entered ? 1 : 0);

  return (
    <section className="seat-picker">
      <h3>{entered ? "You're in the presale draw" : 'Enter the presale draw'}</h3>
      <p>
        {event.opens_at && <>Tickets go on sale {when(event.opens_at)}. </>}
        We'll pick {plural(draw.places, 'winner')}, who can buy for {duration(draw.seconds)}{' '}
        before everyone else.
      </p>
      {others > 0 && (
        <p>
          {plural(others, entered ? 'other person has' : 'person has',
            entered ? 'other people have' : 'people have')}{' '}
          entered.
        </p>
      )}
      {!customer ? (
        <p>Enter your name at the top to enter.</p>
      ) : (
        !entered && (
          <button className="primary" disabled={busy} onClick={enter}>
            {busy ? 'Entering…' : 'Enter the draw'}
          </button>
        )
      )}
      {refusal && (
        <p className="refusal" role="alert">
          {refusal}
        </p>
      )}
    </section>
  );
}

interface PresaleProps {
  draw: Draw;
  customer: string;
  /** Server clock minus browser clock, in ms */
  offset: number;
}

/** During the presale: who can buy, and when everyone else can */
export function Presale({ draw, customer, offset }: PresaleProps) {
  const left = Date.parse(draw.ends_at ?? '') - (useNow(250) + offset);
  const time = left > 0 ? `in ${clock(left)}` : 'any moment now';
  const won = draw.winners.includes(customer);
  return (
    <div className={won ? 'outcome green' : 'outcome'}>
      <div>
        <strong>
          {won
            ? 'You won early access!'
            : draw.entrants.includes(customer)
              ? "You didn't win the presale draw"
              : "It's the presale"}
        </strong>
        <p className="clock">
          {won
            ? `Choose your seats now. Everyone else can buy ${time}.`
            : `The winners of the draw are choosing their seats. You can buy ${time}.`}
        </p>
      </div>
    </div>
  );
}
