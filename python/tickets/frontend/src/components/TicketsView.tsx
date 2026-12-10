import { api } from '../api';
import { compareSeats, moment, plural } from '../format';
import type { Ticket } from '../types';
import { usePolling } from '../usePolling';
import { Badge } from './Badge';

interface Props {
  customer: string;
  onOpenEvent: (id: string) => void;
}

export function TicketsView({ customer, onOpenEvent }: Props) {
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
      <h2>My tickets</h2>
      <p className="lead">
        {customer ? `Tickets bought as ${customer}.` : 'Enter your name at the top to see your tickets.'}
      </p>
      {error !== null && !tickets && <p className="error">Couldn't load your tickets.</p>}
      {tickets && tickets.length === 0 && customer && (
        <p className="empty">No tickets yet. Hold some seats on an event and check out.</p>
      )}
      {[...groups.entries()].map(([eventId, group]) => {
        const valid = group.filter((t) => t.status === 'valid').length;
        const sorted = [...group].sort((a, b) => compareSeats(a.seat, b.seat));
        return (
          <section className="ticket-group" key={eventId}>
            <header>
              <h3>
                <button className="link" onClick={() => onOpenEvent(eventId)}>
                  {group[0].event_name}
                </button>
              </h3>
              <span>
                {plural(valid, 'valid ticket')}
                {valid < group.length && `, ${group.length - valid} refunded`}
              </span>
            </header>
            <table>
              <thead>
                <tr>
                  <th>Seat</th>
                  <th>Status</th>
                  <th>Bought</th>
                </tr>
              </thead>
              <tbody>
                {sorted.map((t) => (
                  <tr key={t.id} className={t.status}>
                    <td>
                      <strong>{t.seat}</strong>
                    </td>
                    <td>
                      <Badge tone={t.status === 'valid' ? 'green' : 'red'}>
                        {t.status === 'valid' ? 'Valid' : 'Refunded'}
                      </Badge>
                    </td>
                    <td>{moment(t.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        );
      })}
    </div>
  );
}
