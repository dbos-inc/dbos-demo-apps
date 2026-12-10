import { api } from '../api';
import { Offline } from '../components/Offline';
import { compareSeats, plural } from '../format';
import { links } from '../route';
import type { Ticket } from '../types';
import { usePolling } from '../usePolling';

export function MyTickets({ customer }: { customer: string }) {
  const { data: tickets, error } = usePolling(
    () => (customer ? api.tickets(customer) : Promise.resolve([] as Ticket[])),
    3000,
  );

  // Group by event, keeping the newest-first order the API gives
  const groups = new Map<string, Ticket[]>();
  for (const ticket of tickets ?? []) {
    groups.set(ticket.event_id, [...(groups.get(ticket.event_id) ?? []), ticket]);
  }

  return (
    <div className="tickets-view">
      <Offline error={error} />
      <h2>My tickets</h2>
      {!customer && <p className="empty">Enter your name at the top to see your tickets.</p>}
      {customer && tickets?.length === 0 && (
        <p className="empty">
          {customer} has no tickets yet. <a href={links.events}>Find an event</a>
        </p>
      )}
      {[...groups.entries()].map(([eventId, group]) => {
        const refunded = group.filter((t) => t.status === 'refunded').length;
        const sorted = [...group].sort((a, b) => compareSeats(a.seat, b.seat));
        return (
          <section className="ticket-group" key={eventId}>
            <h3>
              <a href={links.event(eventId)}>{group[0].event_name}</a>
            </h3>
            <p className="empty">
              {refunded === 0
                ? plural(group.length, 'ticket')
                : `${plural(group.length - refunded, 'ticket')}, ${refunded} refunded`}
            </p>
            <ul className="stubs">
              {sorted.map((t) => (
                <li key={t.id} className={`stub ${t.status}`}>
                  <span>{t.status === 'valid' ? 'Seat' : 'Refunded'}</span>
                  <strong>{t.seat}</strong>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
