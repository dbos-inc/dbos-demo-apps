import { plural, when } from '../format';
import type { EventDetail, EventSummary } from '../types';

/** Whether only the presale draw's winners can buy, and this customer isn't one */
export const shutOut = ({ draw }: EventDetail, customer: string) =>
  draw?.status === 'presale' && !draw.winners.includes(customer);

/** How an event's sale is going, in a buyer's terms */
export function saleStatus(event: EventSummary): { text: string; tone: 'open' | 'soon' | 'over' } {
  const { available, held } = event.counts;
  switch (event.status) {
    case 'draft':
      return {
        text: event.opens_at ? `On sale ${when(event.opens_at)}` : 'Not on sale yet',
        tone: 'soon',
      };
    case 'closed':
      return { text: 'Sales have ended', tone: 'over' };
    case 'cancelled':
      return { text: 'Cancelled', tone: 'over' };
    case 'on_sale':
      if (available > 0) return { text: `${plural(available, 'seat')} left`, tone: 'open' };
      // A held seat comes back if its buyer doesn't pay
      if (held > 0) return { text: 'Every seat is taken right now', tone: 'soon' };
      return { text: 'Sold out', tone: 'over' };
  }
}
