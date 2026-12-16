"""An event's box office, as a DBOS durable object.

Each event is one Event object, addressed by the event's ID. It has two kinds of state:

- Outside the object: the event's rows in the box office's own tables (events, seats, holds,
  payments, tickets), which the rest of the app reads with plain SQL. The object's methods
  are the only code that changes those rows.
- Inside the object: its presale draw, its waitlist, and the sales alerts it has sent, in
  self.state. Nothing else in the app needs them, except by asking the object.

The two never commit together, so nothing that must always agree is split between them. Where
a method changes both, it's the workflow that makes sure that both changes happen.

What makes the object interesting is that its methods don't all run one at a time.
Each runs with the concurrency its rule needs:

- hold runs concurrently: thousands of buyers can take seats at once, and row locks in
  Postgres keep two of them off the same seat.
- checkout, release and expire run one at a time per hold, on a queue partitioned by hold
  ID, so a hold can't expire while its card is being charged.
- create, open_sale, end_presale, close_sale, cancel, send_alerts, enter_draw and the
  waitlist's methods run one at a time per event, on a queue partitioned by event ID: the
  event's mailbox.

Because holds and checkouts don't wait in the mailbox, the mailbox alone can't keep them
away from a cancellation. The database does: taking seats and issuing tickets each read the
event's row FOR SHARE, and cancel's UPDATE of that row waits for them.
"""

import json
import random
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import sqlalchemy as sa
from dbos import (
    DBOS,
    DurableObject,
    SetEnqueueOptions,
    SetWorkflowID,
    WorkflowHandle,
    error,
)

from db import ds
from payments import charge_card, refund_charge

# One call at a time per event: the event's mailbox
MAILBOX = "box-office-mailbox"
# One checkout, give-back or expiry at a time per hold
CHECKOUT = "box-office-checkout"
# Refunds, several at a time
REFUNDS = "box-office-refunds"

# The organizer gets an alert when this much of the event, in percent, has been sold
MILESTONES = (50, 90, 100)
# In an event's state, the key of a customer's entry in the presale draw starts with this
ENTRANT = "entrant:"
# How long a refund of a charge that issued no tickets waits before trying the provider again
VOID_RETRY_SECONDS = 30.0


def register_queues() -> None:
    DBOS.register_queue(MAILBOX, partition_concurrency=1, polling_interval_sec=0.1)
    DBOS.register_queue(CHECKOUT, partition_concurrency=1, polling_interval_sec=0.1)
    DBOS.register_queue(REFUNDS, worker_concurrency=10, polling_interval_sec=0.2)


def in_mailbox(
    method: Callable[..., Any], *args: Any, delay_seconds: Optional[float] = None
) -> WorkflowHandle[Any]:
    """Run an event method in the event's mailbox, after the calls already waiting there."""
    with SetEnqueueOptions(
        queue_partition_key=method.__self__.object_id, delay_seconds=delay_seconds
    ):
        return DBOS.enqueue_workflow(MAILBOX, method, *args)


def for_hold(
    method: Callable[..., Any],
    hold_id: str,
    workflow_id: str,
    *args: Any,
    delay_seconds: Optional[float] = None,
) -> WorkflowHandle[Any]:
    """Run an event method on a hold, after any other call on that hold. Calls with the
    same workflow ID run once: a repeated request gets the first one's handle."""
    with SetWorkflowID(workflow_id), SetEnqueueOptions(
        queue_partition_key=hold_id, delay_seconds=delay_seconds
    ):
        return DBOS.enqueue_workflow(CHECKOUT, method, hold_id, *args)


class HoldRefused(Exception):
    """A hold the box office won't grant; the transaction that raises it changes nothing."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(reason, message)
        self.reason = reason
        self.message = message

    def result(self) -> dict[str, Any]:
        """The refusal, as a method's result."""
        return {"refused": {"reason": self.reason, "message": self.message}}


NOT_ON_SALE = HoldRefused("not_on_sale", "Tickets for this event aren't on sale.")
WAITLIST = HoldRefused(
    "waitlist", "Other buyers are waiting for seats. Join the waitlist to get in line."
)
PRESALE = HoldRefused(
    "presale", "Only the winners of the presale draw can buy tickets right now."
)
DRAW_CLOSED = HoldRefused("draw_closed", "This event's presale draw isn't open.")


def over_limit(limit: int) -> HoldRefused:
    return HoldRefused(
        "limit_exceeded", f"You can have at most {limit} seats for this event."
    )


def presale_refusal(
    draw: Optional[dict[str, Any]], customer: str
) -> Optional[HoldRefused]:
    """Why the presale draw keeps this customer from buying, if it does."""
    if draw is None or draw["status"] == "over":
        return None
    if draw["status"] == "open":
        return NOT_ON_SALE  # the sale opens once the winners are picked
    return None if customer in draw["winners"] else PRESALE


@DBOS.step()
def pick_winners(entrants: list[str], places: int) -> list[str]:
    """Pick a presale draw's winners. DBOS records a step's result, so a workflow that picks
    winners and then crashes has the same winners when it recovers."""
    return sorted(random.sample(entrants, min(places, len(entrants))))


@DBOS.step()
def alert_organizer(event_id: str, message: str) -> datetime:
    """Tell the organizer something. This stands in for an email. Returns when it was sent."""
    DBOS.logger.info(f"Alert for the organizer of {event_id}: {message}")
    return datetime.now(timezone.utc)


def enqueue_in_transaction(
    method: Callable[..., Any],
    event_id: str,
    *,
    queue: str,
    partition_key: str,
    workflow_id: str,
    args: list[Any],
    run_at: Optional[datetime] = None,
) -> None:
    """Enqueue an event method from inside the current datasource transaction, with DBOS's
    enqueue_workflow SQL function. The workflow exists only if the transaction commits.
    """
    ds.sql_session().execute(
        sa.text("""
            SELECT dbos.enqueue_workflow(
                workflow_name => CAST(:workflow_name AS text),
                queue_name => CAST(:queue_name AS text),
                positional_args => CAST(:args AS json[]),
                workflow_id => CAST(:workflow_id AS text),
                queue_partition_key => CAST(:partition_key AS text),
                delay_until_epoch_ms => CAST(:run_at_ms AS bigint),
                object_name => 'Event',
                object_id => CAST(:event_id AS text)
            )
            """),
        {
            "workflow_name": method.__qualname__,
            "queue_name": queue,
            "args": [json.dumps(a) for a in args],
            "workflow_id": workflow_id,
            "partition_key": partition_key,
            "run_at_ms": int(run_at.timestamp() * 1000) if run_at else None,
            "event_id": event_id,
        },
    )


def _give_back(event_id: str, hold_id: str, status: str) -> None:
    """Return a hold's seats, take them off its customer's allowance, and close it."""
    s = ds.sql_session()
    hold = (
        s.execute(
            sa.text(
                "UPDATE box_office.holds SET status = :status WHERE id = :hold "
                "RETURNING customer, cardinality(seats) AS n"
            ),
            {"hold": hold_id, "status": status},
        )
        .mappings()
        .one()
    )
    s.execute(
        sa.text(
            "UPDATE box_office.seats SET status = 'available', hold_id = NULL "
            "WHERE hold_id = :hold AND status = 'held'"
        ),
        {"hold": hold_id},
    )
    s.execute(
        sa.text(
            "UPDATE box_office.allocations SET seats = seats - :n "
            "WHERE event_id = :event AND customer = :customer"
        ),
        {"event": event_id, "customer": hold["customer"], "n": hold["n"]},
    )


@DBOS.durable_object("Event")
class Event(DurableObject):
    # ---- The state inside the object ----

    def waitlist(self) -> list[dict[str, Any]]:
        """The customers waiting for seats, the first in line first, and how many each wants.

        Only methods in the mailbox change it, so one can read it and write it back without
        another changing it in between."""
        return self.state.get("waitlist", default=[])

    def draw(self) -> Optional[dict[str, Any]]:
        """The presale draw, if the event has one. Its status is "open" until the sale opens,
        then "presale" while only its winners can buy, and then "over".

        Like the waitlist, only methods in the mailbox change it."""
        return self.state.get("draw")

    def entrants(self) -> list[str]:
        """The customers who have entered the presale draw."""
        keys = self.state.keys()
        return [key.removeprefix(ENTRANT) for key in keys if key.startswith(ENTRANT)]

    def alerts(self) -> list[dict[str, Any]]:
        """The sales alerts that the organizer has been sent, the earliest first."""
        return self.state.get("alerts", default=[])

    # ---- In the mailbox: one at a time per event ----

    @DBOS.workflow()
    def create(self, spec: dict[str, Any]) -> None:
        """Set up the event and its seats, and schedule its sale."""
        spec = dict(spec)
        presale = spec.pop("presale", None)
        if presale is not None:
            # places: how many will win. seconds: how long they have before everyone can buy.
            draw = {"status": "open", **presale, "winners": [], "ends_at": None}
            self.state.set("draw", draw)
        self._insert(spec, has_draw=presale is not None)

    @DBOS.workflow()
    def open_sale(self) -> None:
        """Open the sale, at first only to the winners of the presale draw if there is one."""
        # An event whose closing time has passed while it waited closes instead. Its closing
        # timer has fired already, and found it hadn't opened.
        if self._close_if_past_closing():
            draw = self.draw()
            if draw is not None and draw["status"] == "open":
                self.state.set("draw", {**draw, "status": "over"})  # no winners
            return
        # The winners are picked before the sale opens, so nobody else can get in first. If
        # the closing time passes after this, the closing timer waits its turn in the mailbox.
        self._hold_draw()
        self._set_status("draft", "on_sale")

    def _hold_draw(self) -> None:
        draw = self.draw()
        if draw is None or draw["status"] != "open":
            return
        winners = pick_winners(self.entrants(), draw["places"])
        if not winners:
            self.state.set("draw", {**draw, "status": "over"})
            return
        ends_at = self._from_now(draw["seconds"])
        self.state.set(
            "draw",
            {**draw, "status": "presale", "winners": winners, "ends_at": ends_at},
        )
        in_mailbox(self.end_presale, delay_seconds=draw["seconds"])

    @DBOS.workflow()
    def end_presale(self) -> None:
        """Let everyone buy, not only the winners of the presale draw."""
        self._end_presale()

    def _end_presale(self) -> None:
        draw = self.draw()
        if draw is not None and draw["status"] == "presale":
            self.state.set("draw", {**draw, "status": "over"})

    @DBOS.workflow()
    def close_sale(self) -> None:
        self._set_status("on_sale", "closed")
        self.state.clear("waitlist")
        self._end_presale()

    @DBOS.workflow()
    def cancel(self) -> int:
        """Stop the sale and refund every ticket. Returns how many payments were refunded.
        If a refund fails, so does this; cancelling again refunds the payments that are left.
        """
        payment_ids = self._stop_sale()
        self.state.clear("waitlist")
        self.state.clear("draw")
        # Each refund's workflow ID comes from this workflow's, so a recovered cancellation
        # waits for the refunds it already started, but cancelling again starts new ones
        handles = [
            DBOS.enqueue_workflow(REFUNDS, self.refund, payment_id)
            for payment_id in payment_ids
        ]
        for handle in handles:
            handle.get_result()
        return len(payment_ids)

    @DBOS.workflow()
    def join_waitlist(self, customer: str, count: int) -> dict[str, Any]:
        """Wait in line for up to this many seats. Returns {"waitlist": ...}, without the
        customer if there were seats for them after all, or {"refused": ...}."""
        sale = self._sale_for(customer)
        if not sale["on_sale"]:
            return NOT_ON_SALE.result()
        refusal = presale_refusal(self.draw(), customer)
        if refusal is not None:
            return refusal.result()
        if sale["room"] <= 0:
            return over_limit(sale["limit"]).result()
        waitlist = self.waitlist()
        # Someone who's already in line keeps their place
        waiting = next((w for w in waitlist if w["customer"] == customer), None)
        if waiting is None:
            waitlist.append({"customer": customer, "count": count})
        else:
            waiting["count"] = count
        self.state.set("waitlist", waitlist)
        # Seats may have come back since the customer saw that there were none
        self._offer_free_seats()
        return {"waitlist": self.waitlist()}

    @DBOS.workflow()
    def leave_waitlist(self, customer: str) -> None:
        waitlist = self.waitlist()
        self.state.set("waitlist", [w for w in waitlist if w["customer"] != customer])
        # The customers behind them may want seats that they didn't
        self._offer_free_seats()

    @DBOS.workflow()
    def offer_seats(self) -> None:
        """Hold the seats that have come back for the customers at the front of the line."""
        self._offer_free_seats()

    def _offer_free_seats(self) -> None:
        waitlist = self.waitlist()
        while waitlist:
            first = waitlist[0]
            sale = self._sale_for(first["customer"])
            if not sale["on_sale"] or sale["free"] == 0:
                return
            if sale["room"] > 0:
                count = min(first["count"], sale["free"], sale["room"])
                # A customer is in line only once, so this names one offer
                hold_id = f"{DBOS.workflow_id}-offer-{len(waitlist)}"
                try:
                    self._take_seats(hold_id, first["customer"], None, count)
                except HoldRefused:
                    continue  # something changed since we looked, so look again
            # If the app crashes right here, the customer has their seats but is still in line.
            # The workflow recovers, finds that it has already held the seats, and goes on.
            waitlist = waitlist[1:]
            self.state.set("waitlist", waitlist)

    @DBOS.workflow()
    def send_alerts(self) -> None:
        """Alert the organizer to each sales milestone that has been reached, once."""
        for percent in self._new_milestones():
            message = "Sold out" if percent == 100 else f"{percent}% sold"
            sent_at = alert_organizer(self.object_id, message)
            alert = {"percent": percent, "message": message, "sent_at": sent_at}
            self.state.set("alerts", self.alerts() + [alert])

    def _new_milestones(self) -> list[int]:
        """The milestones that sales have reached, but the organizer hasn't been told about."""
        told = {alert["percent"] for alert in self.alerts()}
        sold = self._percent_sold()
        return [m for m in MILESTONES if m <= sold and m not in told]

    @DBOS.workflow()
    def enter_draw(self, customer: str) -> dict[str, Any]:
        """Enter the presale draw. Returns {"entered": True} or {"refused": ...}.

        This waits in the mailbox, so an entry can't slip in after open_sale has read the
        entrants, and then not be in the draw. Each entry is a key of its own, so entering
        writes one small value, not a list of everyone who has entered.
        """
        draw = self.draw()
        if draw is None or draw["status"] != "open":
            return DRAW_CLOSED.result()
        self.state.set(ENTRANT + customer, True)
        return {"entered": True}

    # ---- Concurrent: any number at once ----

    @DBOS.workflow()
    def hold(
        self, customer: str, seats: Optional[list[str]], count: Optional[int]
    ) -> dict[str, Any]:
        """Hold seats for a customer: these seats, or this many of the best available.
        Returns {"hold": ...} or {"refused": {"reason": ..., "message": ...}}."""
        # This is self.draw() and self.waitlist(), in one read
        inside = self.state.get_many(["draw", "waitlist"])
        refusal = presale_refusal(inside.get("draw"), customer)
        if refusal is not None:
            return refusal.result()
        # Any seats that are free belong to the customers in line. This doesn't wait in the
        # mailbox, so someone may join the line after it looks, but then it was here first.
        if inside.get("waitlist"):
            return WAITLIST.result()
        try:
            return {"hold": self._take_seats(DBOS.workflow_id, customer, seats, count)}
        except HoldRefused as e:
            return e.result()

    @DBOS.workflow()
    def refund(self, payment_id: str) -> None:
        """Refund a payment and its tickets."""
        if self._is_refundable(payment_id):
            refund_charge(payment_id)
            self._mark_refunded(payment_id)

    @DBOS.workflow()
    def void(self, payment_id: str) -> None:
        """Refund whatever was charged by a checkout that issued no tickets.

        No payment row records this charge, so nothing would find it again if this gave up.
        It keeps trying until the provider answers: DBOS sleeps durably, so a crash between
        tries doesn't end it either."""
        while True:
            try:
                refund_charge(payment_id)
                return
            except error.DBOSMaxStepRetriesExceeded:
                DBOS.sleep(VOID_RETRY_SECONDS)

    # ---- One at a time per hold ----

    @DBOS.workflow()
    def checkout(self, hold_id: str, card_token: str) -> str:
        """Charge for a hold and issue its tickets. Returns the outcome."""
        started = self._start_checkout(hold_id)
        if "outcome" in started:
            if started["outcome"] == "expired":
                self._seats_came_back()
            return started["outcome"]
        # The workflow ID is the idempotency key, so a recovered checkout never charges twice
        payment_id = DBOS.workflow_id
        try:
            charge = charge_card(
                payment_id, started["customer"], started["amount"], card_token
            )
        except error.DBOSMaxStepRetriesExceeded:
            # The card may have been charged all the same: a timeout looks like this too. Put
            # the seats back on sale, and refund the charge if there is one. The refund is its
            # own workflow, so it can keep trying without anyone waiting for it.
            self._end_unpaid(hold_id, "released")
            self._seats_came_back()
            DBOS.enqueue_workflow(REFUNDS, self.void, payment_id)
            return "failed"
        if not charge["ok"]:
            self._end_unpaid(hold_id, "declined")
            self._seats_came_back()
            return "declined"
        outcome = self._issue_tickets(hold_id, payment_id, charge["charge_id"])
        if outcome == "cancelled":
            # The event was cancelled while the card was being charged
            DBOS.enqueue_workflow(REFUNDS, self.void, payment_id)
        elif self._new_milestones():
            in_mailbox(self.send_alerts)
        return outcome

    @DBOS.workflow()
    def release(self, hold_id: str) -> str:
        """Give back a hold, unless it has been checked out. Returns the hold's status."""
        status = self._release(hold_id, "released")
        if status == "released":
            self._seats_came_back()
        return status

    @DBOS.workflow()
    def expire(self, hold_id: str) -> str:
        """End a hold whose time is up, unless it has been checked out. Returns its status."""
        # The database's clock sets a hold's time limit, but DBOS starts a delayed workflow by
        # the app server's. If that clock is ahead, it's too soon: come back when time is up.
        seconds_left = self._seconds_left(hold_id)
        if seconds_left > 0:
            with SetEnqueueOptions(
                queue_partition_key=hold_id, delay_seconds=seconds_left
            ):
                DBOS.enqueue_workflow(CHECKOUT, self.expire, hold_id)
            return "held"
        status = self._release(hold_id, "expired")
        if status == "expired":
            self._seats_came_back()
        return status

    def _seats_came_back(self) -> None:
        """Have the mailbox offer the seats that are free again to the waitlist, if there is
        one. Someone joining it adds themselves and then looks for seats; this comes after the
        seats are free, and then looks for them. So at least one of the two sees the other.
        """
        if self.waitlist():
            in_mailbox(self.offer_seats)

    # ---- Transactions on the box office's tables ----

    @ds.transaction(isolation_level="READ COMMITTED")
    def _insert(self, spec: dict[str, Any], has_draw: bool) -> None:
        s = ds.sql_session()
        now = s.execute(sa.text("SELECT clock_timestamp()")).scalar_one()
        opens_at, closes_at = spec["opens_at"], spec["closes_at"]
        # An event with a presale draw always opens by way of open_sale, which holds the draw
        on_sale = opens_at is not None and opens_at <= now and not has_draw
        s.execute(
            sa.text("""
                INSERT INTO box_office.events (id, name, venue, starts_at, status, price_cents,
                    row_count, seats_per_row, hold_seconds, per_customer_limit, opens_at, closes_at)
                VALUES (:id, :name, :venue, :starts_at, :status, :price_cents, :row_count,
                    :seats_per_row, :hold_seconds, :per_customer_limit, :opens_at, :closes_at)
                """),
            {**spec, "id": self.object_id, "status": "on_sale" if on_sale else "draft"},
        )
        s.execute(
            sa.text("""
                INSERT INTO box_office.seats (event_id, id, row_label, row_index, number, status)
                SELECT :id, chr(64 + r) || '-' || n, chr(64 + r), r, n, 'available'
                FROM generate_series(1, :row_count) AS r, generate_series(1, :seats_per_row) AS n
                """),
            {
                "id": self.object_id,
                "row_count": spec["row_count"],
                "seats_per_row": spec["seats_per_row"],
            },
        )
        # The sale's timers commit with the event, and run in its mailbox
        timers = []
        if opens_at is not None and not on_sale:
            timers.append((Event.open_sale, f"open-{self.object_id}", opens_at))
        if closes_at is not None:
            timers.append((Event.close_sale, f"close-{self.object_id}", closes_at))
        for method, workflow_id, run_at in timers:
            enqueue_in_transaction(
                method,
                self.object_id,
                queue=MAILBOX,
                partition_key=self.object_id,
                workflow_id=workflow_id,
                args=[],
                run_at=run_at,
            )

    @ds.transaction(isolation_level="READ COMMITTED")
    def _close_if_past_closing(self) -> bool:
        """Close an event that hasn't opened, if its closing time has passed."""
        closed = ds.sql_session().execute(
            sa.text(
                "UPDATE box_office.events SET status = 'closed' "
                "WHERE id = :id AND status = 'draft' AND closes_at <= clock_timestamp() "
                "RETURNING id"
            ),
            {"id": self.object_id},
        )
        return closed.first() is not None

    @ds.transaction(isolation_level="READ COMMITTED")
    def _set_status(self, from_status: str, to_status: str) -> None:
        ds.sql_session().execute(
            sa.text(
                "UPDATE box_office.events SET status = :to WHERE id = :id AND status = :from"
            ),
            {"id": self.object_id, "from": from_status, "to": to_status},
        )

    @ds.transaction(isolation_level="READ COMMITTED")
    def _stop_sale(self) -> list[str]:
        s = ds.sql_session()
        # Waits for holds and checkouts reading the event to commit; after this, they see it cancelled
        s.execute(
            sa.text("UPDATE box_office.events SET status = 'cancelled' WHERE id = :id"),
            {"id": self.object_id},
        )
        waiting = s.execute(
            sa.text(
                "SELECT id FROM box_office.holds WHERE event_id = :id AND status = 'held' FOR UPDATE"
            ),
            {"id": self.object_id},
        ).scalars()
        for hold_id in list(waiting):
            _give_back(self.object_id, hold_id, "cancelled")
        return list(
            s.execute(
                sa.text(
                    "SELECT id FROM box_office.payments WHERE event_id = :id AND status = 'charged'"
                ),
                {"id": self.object_id},
            ).scalars()
        )

    @ds.transaction(isolation_level="READ COMMITTED")
    def _take_seats(
        self,
        hold_id: str,
        customer: str,
        seats: Optional[list[str]],
        count: Optional[int],
    ) -> dict[str, Any]:
        s = ds.sql_session()
        # FOR SHARE: holds don't block each other, but a cancellation waits for them
        event = (
            s.execute(
                sa.text(
                    "SELECT status, hold_seconds, per_customer_limit, price_cents "
                    "FROM box_office.events WHERE id = :id FOR SHARE"
                ),
                {"id": self.object_id},
            )
            .mappings()
            .one_or_none()
        )
        if event is None or event["status"] != "on_sale":
            raise NOT_ON_SALE
        wanted = len(seats) if seats else (count or 0)
        limit = event["per_customer_limit"]
        # The customer's allowance: one upsert both checks it and claims these seats
        allowed = s.execute(
            sa.text("""
                INSERT INTO box_office.allocations AS a (event_id, customer, seats)
                VALUES (:id, :customer, :n)
                ON CONFLICT (event_id, customer) DO UPDATE SET seats = a.seats + EXCLUDED.seats
                    WHERE a.seats + EXCLUDED.seats <= :limit
                RETURNING seats
                """),
            {"id": self.object_id, "customer": customer, "n": wanted, "limit": limit},
        ).scalar_one_or_none()
        if wanted > limit or allowed is None:
            raise over_limit(limit)
        if seats:
            # These seats. Every hold locks seats front to back, so buyers wanting overlapping
            # seats never deadlock.
            taken = s.execute(
                sa.text("""
                    WITH picked AS (
                        SELECT id FROM box_office.seats
                        WHERE event_id = :id AND id = ANY(:seats) AND status = 'available'
                        ORDER BY row_index, number FOR UPDATE)
                    UPDATE box_office.seats s SET status = 'held', hold_id = :hold
                    FROM picked WHERE s.event_id = :id AND s.id = picked.id
                    RETURNING s.id, s.row_index, s.number
                    """),
                {"id": self.object_id, "hold": hold_id, "seats": seats},
            ).all()
            if len(taken) < len(seats):
                raise HoldRefused(
                    "seats_unavailable", "Some of those seats were just taken."
                )
        else:
            # The best seats left, skipping any another buyer is taking right now. If that
            # leaves too few, let go of the seats and look again, waiting for the other buyers:
            # two buyers who each skipped the other's seats would otherwise both be refused.
            for locking in ("FOR UPDATE SKIP LOCKED", "FOR UPDATE"):
                savepoint = s.begin_nested()
                # The CTE picks the seats once: as an IN (...) subquery, Postgres may run a
                # LIMIT ... SKIP LOCKED query more than once and take more than asked for
                taken = s.execute(
                    sa.text(f"""
                        WITH picked AS (
                            SELECT id FROM box_office.seats
                            WHERE event_id = :id AND status = 'available'
                            ORDER BY row_index, number LIMIT :n {locking})
                        UPDATE box_office.seats s SET status = 'held', hold_id = :hold
                        FROM picked WHERE s.event_id = :id AND s.id = picked.id
                        RETURNING s.id, s.row_index, s.number
                        """),
                    {"id": self.object_id, "hold": hold_id, "n": wanted},
                ).all()
                if len(taken) == wanted:
                    savepoint.commit()
                    break
                savepoint.rollback()  # releases its row locks too
            else:
                raise HoldRefused(
                    "seats_unavailable",
                    f"Only {len(taken)} seats are left." if taken else "Sold out.",
                )
        seat_ids = [r.id for r in sorted(taken, key=lambda r: (r.row_index, r.number))]
        hold = (
            s.execute(
                sa.text("""
                    INSERT INTO box_office.holds (id, event_id, customer, seats, status, expires_at)
                    VALUES (:hold, :id, :customer, :seats, 'held',
                            clock_timestamp() + make_interval(secs => :hold_seconds))
                    RETURNING created_at, expires_at
                    """),
                {
                    "hold": hold_id,
                    "id": self.object_id,
                    "customer": customer,
                    "seats": seat_ids,
                    "hold_seconds": event["hold_seconds"],
                },
            )
            .mappings()
            .one()
        )
        # The hold's expiry commits with it, so no hold is ever left without one
        enqueue_in_transaction(
            Event.expire,
            self.object_id,
            queue=CHECKOUT,
            partition_key=hold_id,
            workflow_id=f"expire-{hold_id}",
            args=[hold_id],
            run_at=hold["expires_at"],
        )
        return {
            "id": hold_id,
            "event_id": self.object_id,
            "customer": customer,
            "seats": seat_ids,
            "status": "held",
            "amount_cents": event["price_cents"] * len(seat_ids),
            "created_at": hold["created_at"],
            "expires_at": hold["expires_at"],
        }

    @ds.transaction(isolation_level="READ COMMITTED")
    def _sale_for(self, customer: str) -> dict[str, Any]:
        """Whether the event is on sale, how many of its seats are free, and how many more of
        them this customer may have."""
        sale = (
            ds.sql_session()
            .execute(
                sa.text("""
                    SELECT e.status = 'on_sale' AS on_sale, e.per_customer_limit AS limit,
                           e.per_customer_limit - coalesce(a.seats, 0) AS room,
                           (SELECT count(*) FROM box_office.seats s
                            WHERE s.event_id = e.id AND s.status = 'available') AS free
                    FROM box_office.events e LEFT JOIN box_office.allocations a
                        ON a.event_id = e.id AND a.customer = :customer
                    WHERE e.id = :id
                    """),
                {"id": self.object_id, "customer": customer},
            )
            .mappings()
            .one()
        )
        return dict(sale)

    @ds.transaction(isolation_level="READ COMMITTED")
    def _percent_sold(self) -> int:
        """How much of the event has been sold, rounded down: 0 if it's been cancelled."""
        return (
            ds.sql_session()
            .execute(
                sa.text(
                    "SELECT count(*) FILTER (WHERE s.status = 'sold') * 100 / nullif(count(*), 0) "
                    "FROM box_office.seats s JOIN box_office.events e ON e.id = s.event_id "
                    "WHERE e.id = :id AND e.status <> 'cancelled'"
                ),
                {"id": self.object_id},
            )
            .scalar_one()
            or 0
        )

    @ds.transaction(isolation_level="READ COMMITTED")
    def _from_now(self, seconds: int) -> datetime:
        """The time this many seconds from now, by the database's clock."""
        return (
            ds.sql_session()
            .execute(
                sa.text("SELECT clock_timestamp() + make_interval(secs => :seconds)"),
                {"seconds": seconds},
            )
            .scalar_one()
        )

    @ds.transaction(isolation_level="READ COMMITTED")
    def _seconds_left(self, hold_id: str) -> float:
        """How long a hold has before it expires: 0 if its time is up, or it has ended."""
        return (
            ds.sql_session()
            .execute(
                sa.text(
                    "SELECT greatest(0, extract(epoch FROM expires_at - clock_timestamp()))"
                    "::float8 FROM box_office.holds WHERE id = :hold AND status = 'held'"
                ),
                {"hold": hold_id},
            )
            .scalar_one_or_none()
            or 0.0
        )

    @ds.transaction(isolation_level="READ COMMITTED")
    def _release(self, hold_id: str, status: str) -> str:
        current = (
            ds.sql_session()
            .execute(
                sa.text(
                    "SELECT status FROM box_office.holds WHERE id = :hold FOR UPDATE"
                ),
                {"hold": hold_id},
            )
            .scalar_one_or_none()
        )
        if current is None:
            return "released"
        if current != "held":
            return str(
                current
            )  # already checked out, given back, expired, or cancelled
        _give_back(self.object_id, hold_id, status)
        return status

    @ds.transaction(isolation_level="READ COMMITTED")
    def _start_checkout(self, hold_id: str) -> dict[str, Any]:
        hold = (
            ds.sql_session()
            .execute(
                sa.text("""
                    SELECT h.status, h.customer, cardinality(h.seats) AS n,
                           h.expires_at <= clock_timestamp() AS expired,
                           e.status AS event_status, e.price_cents
                    FROM box_office.holds h JOIN box_office.events e ON e.id = h.event_id
                    WHERE h.id = :hold FOR UPDATE OF h
                    """),
                {"hold": hold_id},
            )
            .mappings()
            .one_or_none()
        )
        if hold is None:
            return {"outcome": "released"}
        if hold["status"] == "purchased":
            return {"outcome": "already_purchased"}
        if hold["status"] != "held":
            return {"outcome": hold["status"]}
        if hold["expired"] or hold["event_status"] == "cancelled":
            outcome = "expired" if hold["expired"] else "cancelled"
            _give_back(self.object_id, hold_id, outcome)
            return {"outcome": outcome}
        ds.sql_session().execute(
            sa.text("UPDATE box_office.holds SET status = 'paying' WHERE id = :hold"),
            {"hold": hold_id},
        )
        return {"customer": hold["customer"], "amount": hold["price_cents"] * hold["n"]}

    @ds.transaction(isolation_level="READ COMMITTED")
    def _end_unpaid(self, hold_id: str, status: str) -> None:
        _give_back(self.object_id, hold_id, status)

    @ds.transaction(isolation_level="READ COMMITTED")
    def _issue_tickets(self, hold_id: str, payment_id: str, charge_id: str) -> str:
        s = ds.sql_session()
        event_status = s.execute(
            sa.text("SELECT status FROM box_office.events WHERE id = :id FOR SHARE"),
            {"id": self.object_id},
        ).scalar_one()
        if event_status == "cancelled":
            _give_back(self.object_id, hold_id, "cancelled")
            return "cancelled"
        hold = (
            s.execute(
                sa.text(
                    "SELECT h.customer, h.seats, cardinality(h.seats) * e.price_cents AS amount "
                    "FROM box_office.holds h JOIN box_office.events e ON e.id = h.event_id "
                    "WHERE h.id = :hold FOR UPDATE OF h"
                ),
                {"hold": hold_id},
            )
            .mappings()
            .one()
        )
        params = {
            "payment": payment_id,
            "id": self.object_id,
            "hold": hold_id,
            "customer": hold["customer"],
            "seats": hold["seats"],
            "amount": hold["amount"],
            "charge": charge_id,
        }
        s.execute(
            sa.text(
                "INSERT INTO box_office.payments (id, event_id, hold_id, customer, amount_cents, "
                "charge_id, status) VALUES (:payment, :id, :hold, :customer, :amount, :charge, 'charged')"
            ),
            params,
        )
        s.execute(
            sa.text(
                "INSERT INTO box_office.tickets (id, event_id, seat_id, customer, payment_id, status) "
                "SELECT :payment || '-' || seat, :id, seat, :customer, :payment, 'valid' "
                "FROM unnest(CAST(:seats AS text[])) AS seat"
            ),
            params,
        )
        s.execute(
            sa.text(
                "UPDATE box_office.seats SET status = 'sold' WHERE hold_id = :hold"
            ),
            params,
        )
        s.execute(
            sa.text(
                "UPDATE box_office.holds SET status = 'purchased' WHERE id = :hold"
            ),
            params,
        )
        return "purchased"

    @ds.transaction(isolation_level="READ COMMITTED")
    def _is_refundable(self, payment_id: str) -> bool:
        return (
            ds.sql_session()
            .execute(
                sa.text("SELECT status FROM box_office.payments WHERE id = :payment"),
                {"payment": payment_id},
            )
            .scalar_one()
            == "charged"
        )

    @ds.transaction(isolation_level="READ COMMITTED")
    def _mark_refunded(self, payment_id: str) -> None:
        s = ds.sql_session()
        s.execute(
            sa.text(
                "UPDATE box_office.payments SET status = 'refunded', refunded_at = clock_timestamp() "
                "WHERE id = :payment"
            ),
            {"payment": payment_id},
        )
        s.execute(
            sa.text(
                "UPDATE box_office.tickets SET status = 'refunded' WHERE payment_id = :payment"
            ),
            {"payment": payment_id},
        )


def new_event_id() -> str:
    return f"ev-{uuid.uuid4().hex[:10]}"
