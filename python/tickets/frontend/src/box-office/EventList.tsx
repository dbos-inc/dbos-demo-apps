import { api } from '../api';
import { Offline } from '../components/Offline';
import { DateBlock } from '../components/DateBlock';
import { money, timeOfDay } from '../format';
import { links } from '../route';
import type { EventSummary } from '../types';
import { usePolling } from '../usePolling';
import { saleStatus } from './sale';

// Events you can buy tickets for come first, then those you'll be able to
const ORDER = { open: 0, soon: 1, over: 2 };

// A draft is the organizer's business until its sale has a date
const isPublic = (event: EventSummary) => event.status !== 'draft' || event.opens_at !== null;

/** Every event that is, was or will be on sale */
export function EventList() {
  const { data, error } = usePolling(api.events, 3000);
  const events = data
    ?.filter(isPublic)
    .map((event) => ({ event, sale: saleStatus(event) }))
    .sort((a, b) => ORDER[a.sale.tone] - ORDER[b.sale.tone]);

  return (
    <div className="event-list">
      <Offline error={error} />
      <h1>
        Find your next <span className="grad">night out</span>
      </h1>
      {!events && error === null && <p className="empty">Loading…</p>}
      {events?.length === 0 && (
        <p className="empty">
          Nothing is on sale yet. <a href={links.newEvent}>Create an event</a> backstage.
        </p>
      )}
      <ul>
        {events?.map(({ event, sale }) => (
          <li key={event.id}>
            <a className={`event-card ${sale.tone}`} href={links.event(event.id)}>
              <DateBlock iso={event.starts_at} />
              <span className="event-card-text">
                <strong>{event.name}</strong>
                <span>
                  {event.venue}, {timeOfDay(event.starts_at)}
                </span>
                <span className={`sale ${sale.tone}`}>{sale.text}</span>
              </span>
              <span className="price">{money(event.price_cents)}</span>
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
