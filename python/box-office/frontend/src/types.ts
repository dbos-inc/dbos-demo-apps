// The shapes of the HTTP API in ../API.md

export type EventStatus = 'draft' | 'on_sale' | 'closed' | 'cancelled';
export type SeatStatus = 'available' | 'held' | 'sold';
export type HoldStatus =
  | 'held' // seats reserved, waiting for checkout
  | 'paying' // checkout is charging the card
  | 'purchased' // tickets issued
  | 'expired' // not checked out in time
  | 'released' // given back by the customer
  | 'declined' // card declined; seats released
  | 'cancelled'; // the event was cancelled

export interface EventSummary {
  id: string;
  name: string;
  venue: string;
  starts_at: string;
  status: EventStatus;
  price_cents: number;
  row_count: number;
  seats_per_row: number;
  hold_seconds: number;
  per_customer_limit: number;
  opens_at: string | null;
  closes_at: string | null;
  created_at: string;
  counts: { available: number; held: number; sold: number };
}

export interface Seat {
  id: string; // "A-1"
  row: string; // "A"
  number: number; // 1
  status: SeatStatus;
  customer: string | null; // holder or buyer, if any
}

export interface Activity {
  method: string;
  status: 'ENQUEUED' | 'PENDING' | 'DELAYED';
  count: number;
}

export interface Waiter {
  customer: string;
  count: number; // how many seats they want
}

/** A draw for the chance to buy before everyone else */
export interface Draw {
  status: 'open' | 'presale' | 'over'; // taking entries; only winners can buy; everyone can
  places: number; // how many will win
  seconds: number; // how long only the winners can buy for
  entrants: string[];
  winners: string[]; // empty until they're picked
  ends_at: string | null; // when everyone can buy, once the winners are picked
}

/** Something the organizer has been told about the sale */
export interface Alert {
  percent: number; // of the seats sold
  message: string;
  sent_at: string;
}

export interface EventDetail extends EventSummary {
  seats: Seat[];
  activity: Activity[];
  waitlist: Waiter[]; // first in line first
  draw: Draw | null;
  alerts: Alert[]; // earliest first
  server_time: string;
}

export interface Hold {
  id: string;
  event_id: string;
  customer: string;
  seats: string[];
  status: HoldStatus;
  amount_cents: number;
  created_at: string;
  expires_at: string;
}

export interface Ticket {
  id: string;
  event_id: string;
  event_name: string;
  seat: string;
  customer: string;
  status: 'valid' | 'refunded';
  created_at: string;
}

export interface Payment {
  id: string;
  customer: string;
  seats: string[];
  amount_cents: number;
  status: 'charged' | 'refunded';
  created_at: string;
  refunded_at: string | null;
}

export interface NewEvent {
  name: string;
  venue: string;
  starts_at: string;
  row_count: number;
  seats_per_row: number;
  price_cents: number;
  hold_seconds: number;
  per_customer_limit: number;
  opens_at: string | null;
  closes_at: string | null;
  presale: { places: number; seconds: number } | null;
}

export interface NewHold {
  customer: string;
  seats?: string[] | null;
  count?: number | null;
}

export type Outcome =
  | 'purchased'
  | 'declined'
  | 'failed'
  | 'expired'
  | 'released'
  | 'cancelled'
  | 'already_purchased';

export interface CheckoutResult {
  outcome: Outcome;
  hold: Hold;
  tickets: Ticket[];
}
