import { useState, type FormEvent } from 'react';
import { api, errorMessage } from '../api';
import { sampleEventName, sampleVenue } from '../samples';
import type { NewEvent as NewEventBody } from '../types';

type Opening = 'now' | 'at' | 'by_hand';

/** A Date as the value of a datetime-local input, in local time */
function toLocalInput(date: Date) {
  const pad = (n: number) => String(n).padStart(2, '0');
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}`
  );
}

// A datetime-local value has no offset, so Date reads it as local time
const fromLocalInput = (value: string) => new Date(value);

function nextWeekEvening() {
  const date = new Date();
  date.setDate(date.getDate() + 7);
  date.setHours(19, 30, 0, 0);
  return toLocalInput(date);
}

function inAFewMinutes(minutes: number) {
  const date = new Date(Date.now() + minutes * 60_000);
  date.setSeconds(0, 0);
  return toLocalInput(date);
}

interface Form {
  name: string;
  venue: string;
  startsAt: string;
  rows: string;
  seatsPerRow: string;
  price: string;
  holdSeconds: string;
  limit: string;
  opening: Opening;
  opensAt: string;
  presale: boolean;
  places: string;
  presaleSeconds: string;
  closes: boolean;
  closesAt: string;
}

const initialForm = (): Form => ({
  name: sampleEventName(),
  venue: sampleVenue(),
  startsAt: nextWeekEvening(),
  rows: '10',
  seatsPerRow: '20',
  price: '45',
  holdSeconds: '60',
  limit: '4',
  opening: 'now',
  opensAt: inAFewMinutes(2),
  presale: false,
  places: '10',
  presaleSeconds: '60',
  closes: false,
  closesAt: inAFewMinutes(30),
});

/** Whole number in [min, max], or null */
function whole(value: string, min: number, max: number) {
  const n = Number(value);
  return value.trim() !== '' && Number.isInteger(n) && n >= min && n <= max ? n : null;
}

/** Check the form against the ranges the API accepts */
function validate(form: Form): NewEventBody | string {
  const name = form.name.trim();
  const venue = form.venue.trim();
  if (!name || name.length > 80) return 'Enter a name of 1 to 80 characters.';
  if (!venue || venue.length > 80) return 'Enter a venue of 1 to 80 characters.';
  const startsAt = fromLocalInput(form.startsAt);
  if (!form.startsAt || isNaN(startsAt.getTime())) return 'Enter the date and time of the event.';
  const rows = whole(form.rows, 1, 26);
  if (rows === null) return 'Rows must be a whole number from 1 to 26.';
  const seatsPerRow = whole(form.seatsPerRow, 1, 40);
  if (seatsPerRow === null) return 'Seats per row must be a whole number from 1 to 40.';
  const dollars = Number(form.price);
  const cents = Math.round(dollars * 100);
  if (form.price.trim() === '' || isNaN(dollars) || cents < 0 || cents > 100_000) {
    return 'Price must be from $0 to $1,000.';
  }
  const holdSeconds = whole(form.holdSeconds, 10, 900);
  if (holdSeconds === null) return 'Hold time must be from 10 to 900 seconds.';
  const limit = whole(form.limit, 1, 10);
  if (limit === null) return 'The per-customer limit must be from 1 to 10 seats.';

  let opensAt: Date | null = null;
  if (form.opening === 'now') opensAt = new Date();
  if (form.opening === 'at') {
    opensAt = fromLocalInput(form.opensAt);
    if (!form.opensAt || isNaN(opensAt.getTime())) return 'Enter when the sale opens.';
  }
  let presale: NewEventBody['presale'] = null;
  if (form.opening === 'at' && form.presale) {
    if (opensAt === null || opensAt <= new Date()) {
      return 'With a presale draw, the sale must open at a later time.';
    }
    const places = whole(form.places, 1, 1000);
    if (places === null) return 'The draw must have from 1 to 1000 winners.';
    const seconds = whole(form.presaleSeconds, 10, 900);
    if (seconds === null) return 'The presale must last from 10 to 900 seconds.';
    presale = { places, seconds };
  }
  let closesAt: Date | null = null;
  if (form.closes) {
    closesAt = fromLocalInput(form.closesAt);
    if (!form.closesAt || isNaN(closesAt.getTime())) return 'Enter when the sale closes.';
    if (closesAt <= (opensAt ?? new Date())) return 'The sale must close after it opens.';
  }

  return {
    name,
    venue,
    starts_at: startsAt.toISOString(),
    row_count: rows,
    seats_per_row: seatsPerRow,
    price_cents: cents,
    hold_seconds: holdSeconds,
    per_customer_limit: limit,
    opens_at: opensAt?.toISOString() ?? null,
    closes_at: closesAt?.toISOString() ?? null,
    presale,
  };
}

export function NewEvent({ onCreated }: { onCreated: (id: string) => void }) {
  const [form, setForm] = useState(initialForm);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const set = <K extends keyof Form>(key: K, value: Form[K]) =>
    setForm((f) => ({ ...f, [key]: value }));
  const text = (key: keyof Form) => ({
    value: form[key] as string,
    onChange: (e: { target: { value: string } }) => set(key, e.target.value),
  });

  const create = async (e: FormEvent) => {
    e.preventDefault();
    const body = validate(form);
    if (typeof body === 'string') {
      setError(body);
      return;
    }
    setCreating(true);
    setError(null);
    try {
      onCreated((await api.createEvent(body)).id);
    } catch (err) {
      setError(errorMessage(err, "Couldn't create the event. Please try again."));
      setCreating(false);
    }
  };

  return (
    <form className="new-event" onSubmit={create} noValidate>
      <h1>New event</h1>
      <p>
        The event gets its own durable object, which sells its seats from the moment the sale
        opens until it closes.
      </p>
      <label>
        Name
        <input required maxLength={80} autoFocus {...text('name')} />
      </label>
      <label>
        Venue
        <input required maxLength={80} {...text('venue')} />
      </label>
      <button
        type="button"
        className="link suggest"
        onClick={() => setForm((f) => ({ ...f, name: sampleEventName(), venue: sampleVenue() }))}
      >
        Suggest another name and venue
      </button>
      <label>
        Date and time
        <input type="datetime-local" required {...text('startsAt')} />
      </label>

      <div className="fields">
        <label>
          Rows
          <input type="number" min={1} max={26} {...text('rows')} />
        </label>
        <label>
          Seats per row
          <input type="number" min={1} max={40} {...text('seatsPerRow')} />
        </label>
        <label>
          Price ($)
          <input type="number" min={0} max={1000} step={0.01} {...text('price')} />
        </label>
      </div>
      <div className="fields">
        <label>
          Hold time (seconds)
          <input type="number" min={10} max={900} {...text('holdSeconds')} />
        </label>
        <label>
          Seats per customer
          <input type="number" min={1} max={10} {...text('limit')} />
        </label>
      </div>

      <fieldset>
        <legend>Sale opens</legend>
        <div className="choices">
          {(
            [
              ['now', 'Now'],
              ['at', 'At a time'],
              ['by_hand', 'By hand'],
            ] as const
          ).map(([value, label]) => (
            <label key={value} className="choice">
              <input
                type="radio"
                name="opening"
                checked={form.opening === value}
                onChange={() => set('opening', value)}
              />
              <span>{label}</span>
            </label>
          ))}
        </div>
        {form.opening === 'at' && (
          <>
            <input type="datetime-local" aria-label="Sale opens at" {...text('opensAt')} />
            <label className="choice">
              <input
                type="checkbox"
                checked={form.presale}
                onChange={(e) => set('presale', e.target.checked)}
              />
              <span>Hold a presale draw</span>
            </label>
          </>
        )}
        {form.opening === 'at' && form.presale && (
          <>
            <p className="hint">
              Until the sale opens, customers can enter a draw. Its winners get to buy before
              everyone else.
            </p>
            <div className="fields">
              <label>
                Winners
                <input type="number" min={1} max={1000} {...text('places')} />
              </label>
              <label>
                Presale time (seconds)
                <input type="number" min={10} max={900} {...text('presaleSeconds')} />
              </label>
            </div>
          </>
        )}
        {form.opening === 'by_hand' && (
          <p className="hint">The event starts as a draft. It stays out of the box office until you open its sale.</p>
        )}
      </fieldset>

      <fieldset>
        <legend>Sale closes</legend>
        <label className="choice">
          <input type="checkbox" checked={form.closes} onChange={(e) => set('closes', e.target.checked)} />
          <span>At a time</span>
        </label>
        {form.closes ? (
          <input type="datetime-local" aria-label="Sale closes at" {...text('closesAt')} />
        ) : (
          <p className="hint">Without a time, the sale stays open until you close it.</p>
        )}
      </fieldset>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button className="primary" disabled={creating}>
        {creating ? 'Creating…' : 'Create event'}
      </button>
    </form>
  );
}
