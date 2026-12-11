import { useEffect, useRef, useState } from 'react';
import { api, errorMessage } from '../api';
import { clock, money, plural, seatList, when } from '../format';
import { links } from '../route';
import type { EventDetail, Hold, Outcome, Ticket } from '../types';
import { useNow } from '../useNow';
import { usePolling } from '../usePolling';
import { DrawEntry, Presale } from './Draw';
import { shutOut } from './sale';
import { SeatPicker } from './SeatPicker';

const CARDS = [
  { number: '4242 4242 4242 4242', label: 'Test card 4242 (works)' },
  { number: '4000 0000 0000 0002', label: 'Test card 0002 (declined)' },
];

interface Finished {
  hold: Hold;
  outcome: Outcome;
  tickets: Ticket[];
}

const OUTCOMES: Record<Outcome, { tone: string; title: string; text: string }> = {
  purchased: { tone: 'green', title: "You're going!", text: 'Enjoy the show.' },
  already_purchased: { tone: 'green', title: "You're going!", text: 'You had already paid.' },
  declined: {
    tone: 'red',
    title: 'Your card was declined',
    text: 'Choose your seats again to try another card.',
  },
  failed: {
    tone: 'red',
    title: "We couldn't take your payment",
    text: "You don't have these seats any more. If your card was charged, you'll get the money back.",
  },
  expired: {
    tone: 'red',
    title: 'Time ran out',
    text: "You didn't pay in time, so we put these seats back on sale.",
  },
  released: { tone: 'neutral', title: 'You gave up your seats', text: "They're back on sale." },
  cancelled: {
    tone: 'red',
    title: 'This event was cancelled',
    text: "You don't have these seats any more. If your card was charged, you'll get the money back.",
  },
};

type Kind = 'checkout' | 'release';

const isActive = (h: Hold) => h.status === 'held' || h.status === 'paying';

function closedNote(event: EventDetail) {
  switch (event.status) {
    case 'draft':
      return event.opens_at
        ? `Tickets go on sale ${when(event.opens_at)}.`
        : "Tickets aren't on sale yet.";
    case 'closed':
      return 'Ticket sales have ended.';
    case 'cancelled':
      return 'This event was cancelled. Everyone who bought a ticket gets their money back.';
    case 'on_sale':
      return null;
  }
}

interface Props {
  event: EventDetail;
  customer: string;
  /** Seats selected on the map */
  picked: string[];
  /** How many more seats the customer may have */
  room: number;
  /** Server clock minus browser clock, in ms */
  offset: number;
  onClear: () => void;
  onChanged: () => void;
}

/** The customer's order: the seats being held for them to pay for, how earlier orders ended,
 * and choosing more seats */
export function Order({ event, customer, picked, room, offset, onClear, onChanged }: Props) {
  const { data: holds, refresh } = usePolling(
    () => (customer ? api.holds(event.id, customer) : Promise.resolve([] as Hold[])),
    2000,
  );
  const [finished, setFinished] = useState<Finished[]>([]);
  // Holds this page is checking out or releasing
  const [working, setWorking] = useState<Record<string, { hold: Hold; kind: Kind }>>({});
  const [cards, setCards] = useState<Record<string, string>>({});
  const [failed, setFailed] = useState<string | null>(null);
  // Holds whose ending this page has handled itself
  const handled = useRef(new Set<string>());
  const seen = useRef<Hold[]>([]);

  const finish = (hold: Hold, outcome: Outcome, tickets: Ticket[]) =>
    setFinished((f) => [{ hold, outcome, tickets }, ...f.filter((x) => x.hold.id !== hold.id)].slice(0, 4));

  // A hold that drops out of the list ended elsewhere: its expiry timer fired, the event was
  // cancelled, or another tab checked it out. Look up how it ended.
  useEffect(() => {
    if (!holds) return;
    const ids = new Set(holds.map((h) => h.id));
    const gone = seen.current.filter((h) => !ids.has(h.id) && !handled.current.has(h.id));
    seen.current = holds;
    for (const hold of gone) {
      handled.current.add(hold.id);
      api
        .getHold(hold.id)
        .then((latest) => {
          if (isActive(latest)) return;
          finish(latest, latest.status as Outcome, []);
          // If this page lost touch with the box office, it now knows what happened
          setFailed(null);
        })
        .catch(() => {});
    }
  }, [holds]);

  const act = async (hold: Hold, kind: Kind, action: () => Promise<Finished>, problem: string) => {
    handled.current.add(hold.id);
    setWorking((w) => ({ ...w, [hold.id]: { hold, kind } }));
    setFailed(null);
    try {
      const result = await action();
      finish(result.hold, result.outcome, result.tickets);
    } catch (e) {
      handled.current.delete(hold.id);
      setFailed(errorMessage(e, problem));
    } finally {
      setWorking((w) => {
        const rest = { ...w };
        delete rest[hold.id];
        return rest;
      });
      refresh();
      onChanged();
    }
  };

  const pay = (hold: Hold) =>
    act(
      hold,
      'checkout',
      () => api.checkout(hold.id, cards[hold.id] ?? CARDS[0].number),
      "We couldn't reach the box office. If your payment went through, you'll see so here.",
    );

  const giveUp = (hold: Hold) =>
    act(
      hold,
      'release',
      async () => {
        const latest = await api.release(hold.id);
        const outcome = (latest.status === 'held' ? 'released' : latest.status) as Outcome;
        return { hold: latest, outcome, tickets: [] };
      },
      "We couldn't give up your seats. Please try again.",
    );

  // Keep showing a hold while this page waits on its checkout, even after the list drops it
  const shown = [...(holds ?? [])];
  for (const { hold } of Object.values(working)) {
    if (!shown.some((h) => h.id === hold.id)) shown.push(hold);
  }

  const note = closedNote(event);
  const { draw } = event;
  const changed = () => {
    refresh();
    onChanged();
  };

  return (
    <aside className="order" aria-label="Your order">
      {shown.map((hold) => {
        const kind = working[hold.id]?.kind ?? (hold.status === 'paying' ? 'checkout' : null);
        return (
          <article className="hold" key={hold.id}>
            <header>
              <h3>Your seats</h3>
              <strong>{seatList(hold.seats)}</strong>
            </header>
            {kind === 'checkout' ? (
              <p className="working">
                <span className="spinner" aria-hidden="true" />
                Taking your payment…
              </p>
            ) : kind === 'release' ? (
              <p className="working">
                <span className="spinner" aria-hidden="true" />
                Giving up your seats…
              </p>
            ) : (
              <>
                <Countdown hold={hold} offset={offset} />
                <label>
                  Pay with
                  <select
                    value={cards[hold.id] ?? CARDS[0].number}
                    onChange={(e) => setCards((c) => ({ ...c, [hold.id]: e.target.value }))}
                  >
                    {CARDS.map((card) => (
                      <option key={card.number} value={card.number}>
                        {card.label}
                      </option>
                    ))}
                  </select>
                </label>
                <button className="primary" onClick={() => pay(hold)}>
                  Pay {money(hold.amount_cents)}
                </button>
                <button className="link" onClick={() => giveUp(hold)}>
                  Give up these seats
                </button>
              </>
            )}
          </article>
        );
      })}
      {failed && (
        <p className="error" role="alert">
          {failed}
        </p>
      )}
      {finished.map(({ hold, outcome, tickets }) => {
        const o = OUTCOMES[outcome] ?? OUTCOMES.released;
        const seats = tickets.length > 0 ? tickets.map((t) => t.seat) : hold.seats;
        return (
          <div className={`outcome ${o.tone}`} key={hold.id} role="status">
            <div>
              <strong>{o.title}</strong>
              <p>
                {plural(seats.length, 'seat')}: {seatList(seats)}. {o.text}
              </p>
              {o.tone === 'green' && <a href={links.tickets}>See my tickets</a>}
            </div>
            <button
              aria-label="Dismiss"
              onClick={() => setFinished((f) => f.filter((x) => x.hold.id !== hold.id))}
            >
              ×
            </button>
          </div>
        );
      })}
      {event.status === 'on_sale' && draw?.status === 'presale' && (
        <Presale draw={draw} customer={customer} offset={offset} />
      )}
      {event.status === 'draft' && draw?.status === 'open' ? (
        <DrawEntry event={event} draw={draw} customer={customer} onChanged={onChanged} />
      ) : note ? (
        <p>{note}</p>
      ) : !customer ? (
        <p>Enter your name at the top to buy tickets.</p>
      ) : shutOut(event, customer) ? null : (
        <SeatPicker
          event={event}
          customer={customer}
          picked={picked}
          room={room}
          more={shown.length > 0}
          onClear={onClear}
          onChanged={changed}
        />
      )}
    </aside>
  );
}

function Countdown({ hold, offset }: { hold: Hold; offset: number }) {
  const now = useNow(250) + offset;
  const expires = Date.parse(hold.expires_at);
  const total = Math.max(1, expires - Date.parse(hold.created_at));
  const left = Math.max(0, expires - now);
  return (
    <div className={left < 10_000 ? 'countdown low' : 'countdown'}>
      <span>{left > 0 ? `Yours for ${clock(left)}` : 'Time is up'}</span>
      <span className="meter">
        <span style={{ width: `${(100 * left) / total}%` }} />
      </span>
    </div>
  );
}
