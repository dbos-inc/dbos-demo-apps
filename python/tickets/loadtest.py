"""Send a crowd of buyers at one event, then check that nothing was oversold.

Each buyer holds a few of the best seats left, then checks out, has their card declined,
gives the seats back, or walks away and lets the hold expire. When the event is sold out,
the script waits for the last holds to expire and checks the box office's tables.

    uv run python loadtest.py                 # holds run concurrently
    uv run python loadtest.py --via mailbox   # holds wait in the event's mailbox, one at a time

Run it against a running app (uv run python main.py).
"""

import argparse
import os
import random
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import sqlalchemy as sa

DATABASE_URL = os.environ.get(
    "DBOS_DATABASE_URL", "postgresql+psycopg://postgres:dbos@localhost:5432/tickets"
)

DECLINED = "4000 0000 0000 0002"
CHARGED = "4242 4242 4242 4242"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--via", choices=["direct", "mailbox"], default="direct")
    parser.add_argument("--buyers", type=int, default=100, help="buyers at once")
    parser.add_argument("--rows", type=int, default=20)
    parser.add_argument("--seats-per-row", type=int, default=25)
    parser.add_argument("--hold-seconds", type=int, default=15)
    parser.add_argument(
        "--holds-only",
        action="store_true",
        help="every buyer walks away from their hold, to time holds alone",
    )
    args = parser.parse_args()

    client = httpx.Client(base_url=args.url, timeout=120)
    now = datetime.now(timezone.utc)
    event = client.post(
        "/api/events",
        json={
            "name": f"Load test ({args.via})",
            "venue": "Test Arena",
            "starts_at": (now + timedelta(days=30)).isoformat(),
            "row_count": args.rows,
            "seats_per_row": args.seats_per_row,
            "price_cents": 5000,
            "hold_seconds": args.hold_seconds,
            "per_customer_limit": 6,
            "opens_at": now.isoformat(),
            "closes_at": None,
        },
    ).json()
    event_id = event["id"]
    seats = args.rows * args.seats_per_row
    print(
        f"Event {event_id}: {seats} seats, {args.buyers} buyers, holds via {args.via}"
    )

    stats = Stats()
    sold_out = threading.Event()
    started = time.monotonic()
    with ThreadPoolExecutor(args.buyers) as pool:
        for n in range(args.buyers):
            pool.submit(buyer, args, event_id, n, stats, sold_out)
    elapsed = time.monotonic() - started

    if sold_out.is_set():
        print(f"\nSold out after {elapsed:.1f}s")
    else:
        print(f"\nEvery buyer reached the limit after {elapsed:.1f}s")
    stats.report(elapsed)

    # Abandoned holds still have to expire before every seat is accounted for
    wait = args.hold_seconds + 5
    print(f"\nWaiting {wait}s for the last holds to expire...")
    time.sleep(wait)
    check(event_id)


class Stats:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.hold_latencies: list[float] = []
        self.outcomes: dict[str, int] = {}

    def add(self, outcome: str, latency: float | None = None) -> None:
        with self.lock:
            self.outcomes[outcome] = self.outcomes.get(outcome, 0) + 1
            if latency is not None:
                self.hold_latencies.append(latency)

    def report(self, elapsed: float) -> None:
        lat = sorted(self.hold_latencies)
        print(f"  holds granted: {len(lat)} ({len(lat) / elapsed:.1f} per second)")
        if lat:
            p95 = lat[int(len(lat) * 0.95) - 1] if len(lat) > 1 else lat[0]
            print(
                f"  hold latency:  median {statistics.median(lat) * 1000:.0f} ms, "
                f"95th percentile {p95 * 1000:.0f} ms"
            )
        for outcome, count in sorted(self.outcomes.items()):
            print(f"  {outcome}: {count}")


def buyer(
    args: argparse.Namespace,
    event_id: str,
    n: int,
    stats: Stats,
    sold_out: threading.Event,
) -> None:
    client = httpx.Client(base_url=args.url, timeout=120)
    # The event's ID is in the name, so check() can tell which charges were this event's
    name = f"{event_id}-buyer-{n}"
    rng = random.Random(n)
    try:
        while not sold_out.is_set():
            t = time.monotonic()
            r = client.post(
                f"/api/events/{event_id}/holds",
                json={"customer": name, "count": rng.randint(1, 4), "via": args.via},
            )
            if r.status_code == 409:
                reason = r.json()["detail"]["reason"]
                if reason == "limit_exceeded":
                    # This buyer has all they may have; let someone else buy
                    stats.add("buyer at limit")
                    return
                if "Sold out" in r.json()["detail"]["message"]:
                    sold_out.set()
                    return
                stats.add("refused: " + reason)
                time.sleep(0.2)  # someone else got there first; try again shortly
                continue
            r.raise_for_status()
            hold = r.json()
            stats.add("held", time.monotonic() - t)
            action = (
                "walk away"
                if args.holds_only
                else rng.choices(
                    ["checkout", "declined", "give back", "walk away"], [70, 10, 10, 10]
                )[0]
            )
            if action == "checkout" or action == "declined":
                card = DECLINED if action == "declined" else CHARGED
                result = client.post(
                    f"/api/holds/{hold['id']}/checkout", json={"card": card}
                ).json()
                stats.add("checkout: " + result["outcome"])
            elif action == "give back":
                client.delete(f"/api/holds/{hold['id']}").raise_for_status()
                stats.add("gave back")
            else:
                stats.add("walked away")
    except Exception as e:
        stats.add(f"error: {type(e).__name__}")


def check(event_id: str) -> None:
    """Check the box office's tables directly: what was sold must add up exactly."""
    engine = sa.create_engine(DATABASE_URL)
    checks = {
        "every seat is sold, or available again": """
            SELECT count(*) FROM tickets.seats WHERE event_id = :e AND status = 'held'""",
        "no seat has two valid tickets": """
            SELECT count(*) FROM (SELECT seat_id FROM tickets.tickets
                WHERE event_id = :e AND status = 'valid' GROUP BY seat_id HAVING count(*) > 1) d""",
        "every sold seat has exactly one valid ticket": """
            SELECT count(*) FROM tickets.seats s WHERE s.event_id = :e AND s.status = 'sold'
                AND (SELECT count(*) FROM tickets.tickets t WHERE t.event_id = s.event_id
                     AND t.seat_id = s.id AND t.status = 'valid') <> 1""",
        "every valid ticket's seat is sold": """
            SELECT count(*) FROM tickets.tickets t JOIN tickets.seats s
                ON s.event_id = t.event_id AND s.id = t.seat_id
            WHERE t.event_id = :e AND t.status = 'valid' AND s.status <> 'sold'""",
        "every payment issued one ticket per seat it paid for": """
            SELECT count(*) FROM tickets.payments p JOIN tickets.holds h ON h.id = p.hold_id
            WHERE p.event_id = :e AND cardinality(h.seats) <>
                (SELECT count(*) FROM tickets.tickets t WHERE t.payment_id = p.id)""",
        "every payment's charge is at the provider, for the same amount": """
            SELECT count(*) FROM tickets.payments p
            WHERE p.event_id = :e AND NOT EXISTS (SELECT 1 FROM provider.charges c
                WHERE c.id = p.charge_id AND c.customer = p.customer
                  AND c.amount_cents = p.amount_cents
                  AND c.refunded = (p.status = 'refunded'))""",
        # Starts from the provider's charges, so it finds one the box office knows nothing of
        "no customer was charged twice, or for nothing": """
            SELECT count(*) FROM provider.charges c
            WHERE c.customer LIKE :e || '-buyer-%' AND NOT c.refunded AND NOT EXISTS (
                SELECT 1 FROM tickets.payments p WHERE p.charge_id = c.id)""",
        "no customer's allowance disagrees with their seats": """
            SELECT count(*) FROM tickets.allocations a WHERE a.event_id = :e AND a.seats <>
                (SELECT coalesce(sum(cardinality(h.seats)), 0) FROM tickets.holds h
                 WHERE h.event_id = a.event_id AND h.customer = a.customer
                   AND h.status IN ('held', 'paying', 'purchased'))""",
        "no customer has more than the limit": """
            SELECT count(*) FROM tickets.allocations a JOIN tickets.events e ON e.id = a.event_id
            WHERE a.event_id = :e AND a.seats > e.per_customer_limit""",
    }
    failed = 0
    with engine.connect() as c:
        for name, sql in checks.items():
            bad = c.execute(sa.text(sql), {"e": event_id}).scalar_one()
            print(
                f"  {'ok  ' if bad == 0 else 'FAIL'} {name}"
                + (f" ({bad})" if bad else "")
            )
            failed += bad != 0
        sold = c.execute(
            sa.text(
                "SELECT count(*) FROM tickets.tickets WHERE event_id = :e AND status = 'valid'"
            ),
            {"e": event_id},
        ).scalar_one()
    print(f"\n{sold} tickets sold." if not failed else f"\n{failed} checks failed.")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
