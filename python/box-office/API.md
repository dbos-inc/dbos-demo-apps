# Box Office API

Every path is under `/api`; bodies and responses are JSON. Times are ISO 8601 strings in UTC.

## Types

```ts
type EventStatus = "draft" | "on_sale" | "closed" | "cancelled";
type SeatStatus = "available" | "held" | "sold";
type HoldStatus =
  | "held"        // seats reserved, waiting for checkout
  | "paying"      // checkout is charging the card
  | "purchased"   // tickets issued
  | "expired"     // not checked out in time
  | "released"    // given back by the customer
  | "declined"    // card declined; seats released
  | "cancelled";  // the event was cancelled

interface EventSummary {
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
  opens_at: string | null;   // when the sale opens by itself, if scheduled
  closes_at: string | null;  // when the sale closes by itself, if scheduled
  created_at: string;
  counts: { available: number; held: number; sold: number };
}

interface Seat {
  id: string;          // "A-1": row letter, dash, seat number
  row: string;         // "A"
  number: number;      // 1
  status: SeatStatus;
  customer: string | null;  // holder or buyer, if any
}

interface Activity {
  method: string;      // durable object method, e.g. "checkout", "expire", "refund", "cancel"
  status: "ENQUEUED" | "PENDING" | "DELAYED";
  count: number;
}

interface Waiter {
  customer: string;    // 1..40 chars
  count: number;       // how many seats they want (1..10)
}

interface Draw {
  status: "open"       // customers can enter
    | "presale"        // only the winners can buy
    | "over";          // everyone can buy
  places: number;      // how many will win
  seconds: number;     // how long the presale lasts
  entrants: string[];
  winners: string[];   // empty until the sale opens
  ends_at: string | null;  // when the presale ends, once it has started
}

interface Alert {
  percent: 50 | 90 | 100;  // how much of the event had been sold
  message: string;
  sent_at: string;
}

interface EventDetail extends EventSummary {
  seats: Seat[];          // ordered by row, then number
  activity: Activity[];   // the event's in-flight workflows, grouped
  waitlist: Waiter[];     // first in line first
  draw: Draw | null;      // the presale draw, if there is one; null once the event is cancelled
  alerts: Alert[];        // sales alerts sent to the organizer, earliest first
  server_time: string;    // for countdowns that don't trust the browser clock
}

interface Hold {
  id: string;
  event_id: string;
  customer: string;
  seats: string[];
  status: HoldStatus;
  amount_cents: number;
  created_at: string;
  expires_at: string;
}

interface Ticket {
  id: string;
  event_id: string;
  event_name: string;
  seat: string;
  customer: string;
  status: "valid" | "refunded";
  created_at: string;
}

interface Payment {
  id: string;
  customer: string;
  seats: string[];
  amount_cents: number;
  status: "charged" | "refunded";
  created_at: string;
  refunded_at: string | null;
}
```

Errors use FastAPI's shape: `{"detail": ...}`. A refused hold is `409` with
`{"detail": {"reason": "seats_unavailable" | "limit_exceeded" | "not_on_sale" | "waitlist" | "presale" | "draw_closed", "message": string}}`;
other errors carry a string `detail`. Unknown IDs are `404`.

## Events

| Method and path | Body | Response |
|---|---|---|
| `GET /api/events` | | `{"events": EventSummary[]}`, by `starts_at` |
| `POST /api/events` | `NewEvent` | `EventSummary` |
| `GET /api/events/{id}` | | `EventDetail` |
| `POST /api/events/{id}/open` | | `EventSummary`; opens a `draft` sale, else no change |
| `POST /api/events/{id}/close` | | `EventSummary`; closes an `on_sale` sale, else no change |
| `POST /api/events/{id}/cancel` | | `202 {"status": "cancelling"}`; refunds run in the background. Cancelling again retries any that failed |
| `POST /api/events/{id}/crowd` | | `202 {"status": "coming"}`; simulated buyers take every seat that's left. Before the sale opens, they enter the presale draw instead, and during the presale, only the winners among them buy. `409` if the event isn't on sale and its draw isn't open, or if none of them won |
| `GET /api/events/{id}/sales` | | `{"payments": Payment[]}`, newest first, at most 50 |

```ts
interface NewEvent {
  name: string;               // 1..80 chars
  venue: string;              // 1..80 chars
  starts_at: string;
  row_count: number;          // 1..26
  seats_per_row: number;      // 1..40
  price_cents: number;        // 0..100000
  hold_seconds: number;       // 10..900
  per_customer_limit: number; // 1..10
  opens_at: string | null;    // null: open by hand; now or past: open right away
  closes_at: string | null;   // null: close by hand; else must be after opens_at
  presale?: {                 // hold a presale draw; opens_at must be in the future
    places: number;           // 1..1000
    seconds: number;          // 10..900
  } | null;
}
```

## The presale draw

| Method and path | Body | Response |
|---|---|---|
| `POST /api/events/{id}/draw` | `{"customer": string}` | `{"entered": true}`, or `409` with the reason `draw_closed` |

Customers can enter until the sale opens; entering again changes nothing. Then winners are picked,
and until the presale is over, anyone else who asks for a hold, or to join the waitlist, is refused
with the reason `presale`. If nobody entered, there's no presale.

## The waitlist

| Method and path | Body | Response |
|---|---|---|
| `POST /api/events/{id}/waitlist` | `Waiter` | `{"waitlist": Waiter[]}`, or `409` as above |
| `DELETE /api/events/{id}/waitlist?customer=NAME` | | `{"waitlist": Waiter[]}` |

Seats that come back are held for the customers in line, the first in line first, and appear among
their holds. A customer gets as many of the seats they want as there are, up to their limit, and then
leaves the line. If there are free seats, a customer who joins gets them right away, and isn't in the
response. Joining again changes how many seats a customer wants, but not their place. While anyone is
in line, holds are refused with the reason `waitlist`. The line is cleared when the sale closes.

## Holds and checkout

| Method and path | Body | Response |
|---|---|---|
| `POST /api/events/{id}/holds` | `NewHold` | `201 Hold`, or `409` as above |
| `GET /api/events/{id}/holds?customer=NAME` | | `{"holds": Hold[]}`: that customer's `held` and `paying` holds |
| `GET /api/holds/{id}` | | `Hold` |
| `DELETE /api/holds/{id}` | | `Hold`: released if it was still `held` |
| `POST /api/holds/{id}/checkout` | `{"card": string}` | `CheckoutResult` |

```ts
interface NewHold {
  customer: string;            // 1..40 chars
  seats?: string[] | null;     // these seats...
  count?: number | null;       // ...or this many best available (1..10)
}

interface CheckoutResult {
  outcome: "purchased" | "declined" | "failed" | "expired" | "released" | "cancelled" | "already_purchased";
  hold: Hold;
  tickets: Ticket[];           // the tickets issued, if purchased
}
```

The card `4000 0000 0000 0002` is declined; any other card number is charged. Checkout takes a
second or two, as a real payment would. `failed` means that the payment provider couldn't be
reached: the hold is `released`, and the card is refunded if it was charged after all.

## Customers

| Method and path | Response |
|---|---|
| `GET /api/customers/{name}/tickets` | `{"tickets": Ticket[]}`, newest first |

## For demonstration purposes only

`POST /api/crash` crashes the app, without a response.
