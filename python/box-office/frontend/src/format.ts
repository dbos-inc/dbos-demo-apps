import type { EventStatus } from './types';

export const plural = (n: number, one: string, many = `${one}s`) =>
  `${n} ${n === 1 ? one : many}`;

export const money = (cents: number) =>
  (cents / 100).toLocaleString([], { style: 'currency', currency: 'USD' });

/** "Sat, Dec 12, 7:30 PM" */
export const when = (iso: string) =>
  new Date(iso).toLocaleString([], {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });

/** "7:30 PM" */
export const timeOfDay = (iso: string) =>
  new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

/** "Dec 12" */
export const day = (iso: string) =>
  new Date(iso).toLocaleDateString([], { month: 'short', day: 'numeric' });

/** "Dec 12, 7:30:05 PM": for things that happen seconds apart */
export const moment = (iso: string) =>
  new Date(iso).toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    second: '2-digit',
  });

/** "1 minute" or "90 seconds" */
export const duration = (seconds: number) =>
  seconds % 60 === 0 ? plural(seconds / 60, 'minute') : plural(seconds, 'second');

/** Time left, as "1:05" */
export function clock(ms: number) {
  const seconds = Math.ceil(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

export const STATUS_LABELS: Record<EventStatus, string> = {
  draft: 'Draft',
  on_sale: 'On sale',
  closed: 'Closed',
  cancelled: 'Cancelled',
};

/** Order seat IDs like "A-2" before "A-10" */
export function compareSeats(a: string, b: string) {
  const [rowA, numA] = a.split('-');
  const [rowB, numB] = b.split('-');
  return rowA === rowB ? Number(numA) - Number(numB) : rowA < rowB ? -1 : 1;
}

export const seatList = (seats: string[]) => [...seats].sort(compareSeats).join(', ');
