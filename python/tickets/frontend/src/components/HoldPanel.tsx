import { useEffect, useRef, useState } from 'react';
import { api, errorMessage } from '../api';
import { money, plural, seatList } from '../format';
import type { Hold, Outcome, Ticket } from '../types';
import { useNow } from '../useNow';
import { usePolling } from '../usePolling';

const CARDS = [
  { number: '4242 4242 4242 4242', label: '4242 4242 4242 4242 (charged)' },
  { number: '4000 0000 0000 0002', label: '4000 0000 0000 0002 (declined)' },
];

interface Finished {
  hold: Hold;
  outcome: Outcome;
  tickets: Ticket[];
}

const OUTCOMES: Record<Outcome, { tone: string; title: string; text: string }> = {
  purchased: { tone: 'green', title: 'Purchased.', text: 'Your tickets are in My tickets.' },
  already_purchased: { tone: 'green', title: 'Already purchased.', text: 'See My tickets.' },
  declined: { tone: 'red', title: 'Card declined.', text: 'The seats went back on sale.' },
  failed: {
    tone: 'red',
    title: 'Payment failed.',
    text: 'The seats went back on sale. If your card was charged, it will be refunded.',
  },
  expired: {
    tone: 'red',
    title: 'Hold expired.',
    text: 'Time ran out before checkout, so the seats went back on sale.',
  },
  released: { tone: 'neutral', title: 'Released.', text: 'The seats went back on sale.' },
  cancelled: { tone: 'red', title: 'Event cancelled.', text: 'The hold was cancelled.' },
};

type Kind = 'checkout' | 'release';

const isActive = (h: Hold) => h.status === 'held' || h.status === 'paying';

interface Props {
  eventId: string;
  customer: string;
  holdSeconds: number;
  /** Server clock minus browser clock, in ms */
  offset: number;
  /** Changes when a new hold is made, to load it now */
  signal: number;
  onChanged: () => void;
}

/** The customer's holds on this event, with checkout, and how each one ended */
export function HoldPanel({ eventId, customer, holdSeconds, offset, signal, onChanged }: Props) {
  const { data: holds, refresh } = usePolling(
    () => (customer ? api.holds(eventId, customer) : Promise.resolve([] as Hold[])),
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

  useEffect(() => {
    if (signal) refresh();
  }, [signal, refresh]);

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
          if (!isActive(latest)) finish(latest, latest.status as Outcome, []);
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

  const checkout = (hold: Hold) =>
    act(
      hold,
      'checkout',
      () => api.checkout(hold.id, cards[hold.id] ?? CARDS[0].number),
      "Checkout didn't go through. Please try again.",
    );

  const release = (hold: Hold) =>
    act(
      hold,
      'release',
      async () => {
        const latest = await api.release(hold.id);
        const outcome = (latest.status === 'held' ? 'released' : latest.status) as Outcome;
        return { hold: latest, outcome, tickets: [] };
      },
      "Couldn't release the hold. Please try again.",
    );

  // Keep showing a hold while this page waits on its checkout, even after the list drops it
  const shown = [...(holds ?? [])];
  for (const { hold } of Object.values(working)) {
    if (!shown.some((h) => h.id === hold.id)) shown.push(hold);
  }

  return (
    <aside className="hold-panel" aria-label="Your holds">
      <h3>Your holds</h3>
      {shown.length === 0 && (
        <p className="empty">
          No seats held. Holding seats keeps them yours for {plural(holdSeconds, 'second')} while
          you check out.
        </p>
      )}
      {shown.map((hold) => {
        const kind = working[hold.id]?.kind ?? (hold.status === 'paying' ? 'checkout' : null);
        return (
          <article className="hold" key={hold.id}>
            <header>
              <strong>{seatList(hold.seats)}</strong>
              <span>{money(hold.amount_cents)}</span>
            </header>
            <Countdown hold={hold} offset={offset} />
            {kind ? (
              <p className="working">
                <span className="spinner" aria-hidden="true" />
                {kind === 'checkout' ? 'Charging the card…' : 'Releasing…'}
              </p>
            ) : (
              <>
                <label>
                  Card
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
                <div className="actions">
                  <button className="primary" onClick={() => checkout(hold)}>
                    Checkout
                  </button>
                  <button onClick={() => release(hold)}>Release</button>
                </div>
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
            <p>
              <strong>{o.title}</strong> {seatList(seats)}. {o.text}
            </p>
            <button
              aria-label="Dismiss"
              onClick={() => setFinished((f) => f.filter((x) => x.hold.id !== hold.id))}
            >
              ×
            </button>
          </div>
        );
      })}
      <p className="caption">
        Checkout and expiry run one at a time per hold. A hold can't be bought and released at
        once: whichever starts second waits, then finds the hold already settled.
      </p>
    </aside>
  );
}

function Countdown({ hold, offset }: { hold: Hold; offset: number }) {
  const now = useNow(250) + offset;
  const expires = Date.parse(hold.expires_at);
  const total = Math.max(1, expires - Date.parse(hold.created_at));
  const left = Math.max(0, expires - now);
  const seconds = Math.ceil(left / 1000);
  const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  return (
    <div className={left < 10_000 ? 'countdown low' : 'countdown'}>
      <span>{left > 0 ? `${clock} left` : 'Time is up'}</span>
      <span className="meter">
        <span style={{ width: `${(100 * left) / total}%` }} />
      </span>
    </div>
  );
}
