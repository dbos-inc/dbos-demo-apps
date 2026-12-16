import { useCallback, useMemo, useState } from 'react';
import { ApiError, api } from '../api';
import { DateBlock } from '../components/DateBlock';
import { Offline } from '../components/Offline';
import { SeatLegend, SeatMap } from '../components/SeatMap';
import { money, plural, timeOfDay } from '../format';
import { links } from '../route';
import { usePolling } from '../usePolling';
import { Order } from './Order';
import { saleStatus, shutOut } from './sale';

/** One event: its seats, and beside them the buyer's order */
export function EventPage({ id, customer }: { id: string; customer: string }) {
  const { data: event, error, refresh } = usePolling(() => api.event(id), 1000);
  const [selected, setSelected] = useState<string[]>([]);
  const [overLimit, setOverLimit] = useState(false);

  // Count down by the server's clock, not the browser's
  const serverTime = event?.server_time;
  const offset = useMemo(
    () => (serverTime ? Date.parse(serverTime) - Date.now() : 0),
    [serverTime],
  );

  // A selected seat someone else has just taken drops out of the selection
  const seats = event?.seats;
  const picked = useMemo(() => {
    const available = new Set(seats?.filter((s) => s.status === 'available').map((s) => s.id));
    return selected.filter((seat) => available.has(seat));
  }, [seats, selected]);

  const limit = event?.per_customer_limit ?? 0;
  const mine = seats?.filter((s) => s.customer === customer && s.status !== 'available').length ?? 0;
  const room = Math.max(0, limit - mine);

  const toggle = useCallback(
    (seat: string) => {
      const removing = picked.includes(seat);
      setOverLimit(!removing && picked.length >= room);
      if (removing) setSelected(picked.filter((s) => s !== seat));
      else if (picked.length < room) setSelected([...picked, seat]);
    },
    [picked, room],
  );

  const clear = useCallback(() => {
    setSelected([]);
    setOverLimit(false);
  }, []);

  if (error instanceof ApiError && error.status === 404) {
    return (
      <p className="loading">
        There is no such event. <a href={links.events}>See all events</a>
      </p>
    );
  }
  if (!event) return error === null ? <p className="loading">Loading…</p> : <Offline error={error} />;

  // While anyone is in line, any seats that come free go to them
  const choosable =
    event.status === 'on_sale' && event.waitlist.length === 0 && !shutOut(event, customer);
  const sale = saleStatus(event);

  return (
    <div className="event-view">
      <section className="event-main">
        <Offline error={error} />
        <header className="event-head">
          <DateBlock iso={event.starts_at} />
          <div>
            <h1>{event.name}</h1>
            <p>
              {event.venue}, {timeOfDay(event.starts_at)}
            </p>
            <p>
              {money(event.price_cents)} a seat · <span className={`sale ${sale.tone}`}>{sale.text}</span>
            </p>
          </div>
        </header>
        <div className="event-body seats">
          <SeatMap
            seats={event.seats}
            seatsPerRow={event.seats_per_row}
            customer={customer}
            selected={picked}
            onToggle={choosable && customer !== '' ? toggle : undefined}
          />
          <SeatLegend
            looks={['available', 'selected', 'held-mine', 'sold-mine', 'taken']}
          />
          {overLimit && (
            <p className="hint" role="status">
              You can buy up to {plural(limit, 'seat')} for this event.
            </p>
          )}
        </div>
      </section>
      <Order
        key={customer}
        event={event}
        customer={customer}
        picked={choosable ? picked : []}
        room={room}
        offset={offset}
        onClear={clear}
        onChanged={refresh}
      />
    </div>
  );
}
