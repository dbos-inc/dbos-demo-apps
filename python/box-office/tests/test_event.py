"""The Event durable object, called directly, without the HTTP API."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from dbos import DBOS, SetWorkflowID, WorkflowHandle, error

import event as event_module
import payments
from db import ds
from event import Event, for_hold, in_mailbox, new_event_id
from payments import DECLINED_CARD, tokenize_card
from tests.conftest import eventually, sql

CARD = "4242 4242 4242 4242"


def new_event(**spec: Any) -> Event:
    event = Event.ref(new_event_id())
    in_mailbox(
        event.create,
        {
            "name": "Test night",
            "venue": "The Hall",
            "starts_at": datetime.now(timezone.utc) + timedelta(days=30),
            "row_count": 2,
            "seats_per_row": 5,
            "price_cents": 2500,
            "hold_seconds": 60,
            "per_customer_limit": 4,
            "opens_at": datetime.now(timezone.utc),
            "closes_at": None,
            **spec,
        },
    ).get_result()
    return event


def status(event: Event) -> str:
    return sql(
        "SELECT status FROM box_office.events WHERE id = :id", id=event.object_id
    )[0][0]


def seats(event: Event) -> dict[str, str]:
    rows = sql(
        "SELECT id, status FROM box_office.seats WHERE event_id = :id",
        id=event.object_id,
    )
    return dict(rows)


def hold_status(hold_id: str) -> str:
    return sql("SELECT status FROM box_office.holds WHERE id = :id", id=hold_id)[0][0]


def allowance(event: Event, customer: str) -> int:
    rows = sql(
        "SELECT seats FROM box_office.allocations WHERE event_id = :id AND customer = :c",
        id=event.object_id,
        c=customer,
    )
    return rows[0][0] if rows else 0


def start_checkout(event: Event, hold_id: str, card: str = CARD) -> WorkflowHandle[str]:
    return for_hold(event.checkout, hold_id, f"checkout-{hold_id}", tokenize_card(card))


def checkout(event: Event, hold_id: str, card: str = CARD) -> str:
    return start_checkout(event, hold_id, card).get_result()


def line(event: Event) -> list[tuple[str, int]]:
    return [(w["customer"], w["count"]) for w in event.waitlist()]


def open_seats(event: Event, customer: str) -> list[str]:
    """The seats being held for a customer."""
    return [
        row[0]
        for row in sql(
            "SELECT unnest(seats) FROM box_office.holds "
            "WHERE event_id = :id AND customer = :c AND status = 'held' ORDER BY 1",
            id=event.object_id,
            c=customer,
        )
    ]


def join(event: Event, customer: str, count: int) -> dict[str, Any]:
    return in_mailbox(event.join_waitlist, customer, count).get_result()


def enter(event: Event, customer: str) -> dict[str, Any]:
    return in_mailbox(event.enter_draw, customer).get_result()


def give_back(event: Event, hold_id: str) -> str:
    return for_hold(event.release, hold_id, f"give-back-{hold_id}").get_result()


def test_hold_and_buy(dbos: None) -> None:
    event = new_event()
    assert status(event) == "on_sale"

    hold = event.hold("ada", ["A-1", "A-2"], None)["hold"]
    assert hold["seats"] == ["A-1", "A-2"]
    assert hold["amount_cents"] == 5000
    # Someone else can't have a seat that's held
    refused = event.hold("bob", ["A-2", "A-3"], None)["refused"]
    assert refused["reason"] == "seats_unavailable"
    # ...and a refused hold takes nothing, not even the seat that was free
    assert seats(event)["A-3"] == "available"
    assert allowance(event, "bob") == 0

    assert checkout(event, hold["id"]) == "purchased"
    assert seats(event)["A-1"] == seats(event)["A-2"] == "sold"
    assert sql(
        "SELECT seat_id FROM box_office.tickets WHERE payment_id = :p ORDER BY seat_id",
        p=f"checkout-{hold['id']}",
    ) == [("A-1",), ("A-2",)]
    # Checking out again runs nothing: it's the same workflow, with the same outcome
    assert checkout(event, hold["id"]) == "purchased"
    assert sql("SELECT count(*) FROM provider.charges")[0][0] == 1


def test_best_available(dbos: None) -> None:
    event = new_event(per_customer_limit=6)
    first = event.hold("ada", None, 3)["hold"]
    second = event.hold("bob", None, 3)["hold"]
    assert first["seats"] == ["A-1", "A-2", "A-3"]
    assert second["seats"] == ["A-4", "A-5", "B-1"]
    refused = event.hold("cy", None, 5)["refused"]
    assert (refused["reason"], refused["message"]) == (
        "seats_unavailable",
        "Only 4 seats are left.",
    )


def test_declined_card(dbos: None) -> None:
    event = new_event()
    hold = event.hold("ada", None, 2)["hold"]
    assert checkout(event, hold["id"], DECLINED_CARD) == "declined"
    assert hold_status(hold["id"]) == "declined"
    assert set(seats(event).values()) == {"available"}
    assert allowance(event, "ada") == 0


def test_per_customer_limit(dbos: None) -> None:
    event = new_event(per_customer_limit=4)
    hold = event.hold("ada", None, 3)["hold"]
    assert event.hold("ada", None, 2)["refused"]["reason"] == "limit_exceeded"
    assert event.hold("ada", None, 5)["refused"]["reason"] == "limit_exceeded"
    # Giving seats back makes room again
    for_hold(event.release, hold["id"], f"give-back-{hold['id']}").get_result()
    assert hold_status(hold["id"]) == "released"
    assert allowance(event, "ada") == 0
    assert "hold" in event.hold("ada", None, 4)


def test_hold_expires(dbos: None) -> None:
    event = new_event(hold_seconds=3)
    hold = event.hold("ada", None, 2)["hold"]
    # The hold's expiry was enqueued in the hold's own transaction, to run when it's due
    expiry = DBOS.retrieve_workflow(f"expire-{hold['id']}")
    assert expiry.get_status().status == "DELAYED"
    assert expiry.get_result() == "expired"
    assert hold_status(hold["id"]) == "expired"
    assert set(seats(event).values()) == {"available"}
    assert allowance(event, "ada") == 0
    assert checkout(event, hold["id"]) == "expired"


def test_expiry_that_starts_early(dbos: None) -> None:
    event = new_event(hold_seconds=3)
    hold = event.hold("ada", None, 2)["hold"]
    # As if the app server's clock were ahead of the database's
    early = for_hold(event.expire, hold["id"], "early")
    assert early.get_result() == "held"
    assert hold_status(hold["id"]) == "held"
    # It tries again when the hold's time is up. Cancel the usual expiry, so it's the one.
    DBOS.cancel_workflow(f"expire-{hold['id']}")
    eventually(lambda: hold_status(hold["id"]) == "expired")
    expired_at = sql("SELECT clock_timestamp()")[0][0]
    assert expired_at >= hold["expires_at"]


def test_refused_hold_enqueues_no_expiry(dbos: None) -> None:
    event = new_event()
    event.hold("ada", ["A-1"], None)
    with SetWorkflowID("refused-hold"):
        assert "refused" in event.hold("bob", ["A-1"], None)
    # The expiry's enqueue rolled back with the rest of the hold
    assert DBOS.list_workflows(workflow_ids=["expire-refused-hold"]) == []


def test_concurrent_holds(dbos: None) -> None:
    event = new_event(row_count=3, seats_per_row=10, per_customer_limit=2)

    def buy(n: int) -> dict[str, Any]:
        return event.hold(f"buyer-{n}", None, 2)

    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(buy, range(20)))
    holds = [r["hold"] for r in results if "hold" in r]
    # 30 seats, 2 per hold: 15 holds, and every one got exactly the seats it asked for
    assert len(holds) == 15
    assert all(len(h["seats"]) == 2 for h in holds)
    taken = [s for h in holds for s in h["seats"]]
    assert len(set(taken)) == 30
    assert all(
        r["refused"]["reason"] == "seats_unavailable" for r in results if "refused" in r
    )


def test_best_available_waits_for_locked_seats(dbos: None) -> None:
    event = new_event(row_count=1, seats_per_row=2)
    # Another buyer has one of the last two seats locked, but doesn't end up taking it
    with ThreadPoolExecutor(1) as pool, ds.engine.connect() as other:
        other.exec_driver_sql(
            "SELECT 1 FROM box_office.seats WHERE id = 'A-2' FOR UPDATE"
        )
        holding = pool.submit(event.hold, "ada", None, 2)
        time.sleep(1)
        refused_early = holding.done()
        other.rollback()
        assert not refused_early
        assert holding.result()["hold"]["seats"] == ["A-1", "A-2"]


def test_scheduled_sale(dbos: None) -> None:
    now = datetime.now(timezone.utc)
    event = new_event(
        opens_at=now + timedelta(seconds=2), closes_at=now + timedelta(seconds=4)
    )
    assert status(event) == "draft"
    assert event.hold("ada", None, 1)["refused"]["reason"] == "not_on_sale"
    # The sale's timers are the event's own workflows, waiting to run
    timers = DBOS.list_workflows(
        object_name="Event", object_id=event.object_id, status="DELAYED"
    )
    assert sorted(w.workflow_id for w in timers) == [
        f"close-{event.object_id}",
        f"open-{event.object_id}",
    ]
    eventually(lambda: status(event) == "on_sale")
    eventually(lambda: status(event) == "closed")


def test_opening_after_the_closing_time(dbos: None) -> None:
    # The sale's closing timer finds it hasn't opened, so does nothing
    closes_at = datetime.now(timezone.utc) + timedelta(seconds=1)
    event = new_event(opens_at=None, closes_at=closes_at)
    DBOS.retrieve_workflow(f"close-{event.object_id}").get_result()
    assert status(event) == "draft"
    # Opening it by hand afterwards closes it instead
    in_mailbox(event.open_sale).get_result()
    assert status(event) == "closed"
    assert event.hold("ada", None, 1)["refused"]["reason"] == "not_on_sale"


def test_cancel_refunds_everyone(dbos: None) -> None:
    event = new_event()
    bought = [event.hold(c, None, 2)["hold"] for c in ("ada", "bob")]
    for hold in bought:
        assert checkout(event, hold["id"]) == "purchased"
    waiting = event.hold("cy", None, 1)["hold"]

    assert in_mailbox(event.cancel).get_result() == 2
    assert status(event) == "cancelled"
    assert hold_status(waiting["id"]) == "cancelled"
    assert sql("SELECT DISTINCT status FROM box_office.payments") == [("refunded",)]
    assert sql("SELECT DISTINCT status FROM box_office.tickets") == [("refunded",)]
    assert sql("SELECT DISTINCT refunded FROM provider.charges") == [(True,)]
    assert event.hold("dee", None, 1)["refused"]["reason"] == "not_on_sale"


def test_cancel_during_checkout(dbos: None) -> None:
    event = new_event()
    hold = event.hold("ada", None, 2)["hold"]
    paying = start_checkout(event, hold["id"])
    eventually(lambda: hold_status(hold["id"]) == "paying")
    # Cancelled while the card is being charged: the checkout refunds the charge itself
    in_mailbox(event.cancel).get_result()
    assert paying.get_result() == "cancelled"
    assert hold_status(hold["id"]) == "cancelled"
    assert sql("SELECT count(*) FROM box_office.tickets")[0][0] == 0
    eventually(lambda: sql("SELECT refunded FROM provider.charges") == [(True,)])
    assert set(seats(event).values()) == {"available"}


def test_charge_retries(dbos: None, monkeypatch: pytest.MonkeyPatch) -> None:
    event = new_event()
    hold = event.hold("ada", None, 2)["hold"]
    charge, attempts = payments.provider_charge, []

    def times_out_once(*args: Any) -> dict[str, Any]:
        attempts.append(args)
        result = charge(*args)
        if len(attempts) == 1:
            raise TimeoutError(
                "The provider charged the card, but didn't say so in time"
            )
        return result

    monkeypatch.setattr(payments, "provider_charge", times_out_once)
    assert checkout(event, hold["id"]) == "purchased"
    assert len(attempts) == 2
    assert sql("SELECT refunded FROM provider.charges") == [(False,)]


def test_charge_fails(dbos: None, monkeypatch: pytest.MonkeyPatch) -> None:
    event = new_event()
    hold = event.hold("ada", None, 2)["hold"]
    charge = payments.provider_charge

    def always_times_out(*args: Any) -> dict[str, Any]:
        charge(*args)
        raise TimeoutError("The provider charged the card, but didn't say so in time")

    monkeypatch.setattr(payments, "provider_charge", always_times_out)
    # The provider is down for a while, and the refund's retries run out twice
    refund, refunds = event_module.refund_charge, []

    def down_for_a_while(payment_id: str) -> None:
        refunds.append(payment_id)
        if len(refunds) <= 2:
            raise error.DBOSMaxStepRetriesExceeded("refund_charge", 10, [])
        refund(payment_id)

    monkeypatch.setattr(event_module, "refund_charge", down_for_a_while)
    monkeypatch.setattr(event_module, "VOID_RETRY_SECONDS", 0.1)
    assert checkout(event, hold["id"]) == "failed"
    # Everyone else can buy the seats, and the customer gets their money back in the end
    assert hold_status(hold["id"]) == "released"
    assert set(seats(event).values()) == {"available"}
    assert allowance(event, "ada") == 0
    eventually(lambda: sql("SELECT refunded FROM provider.charges") == [(True,)])
    assert len(refunds) == 3


def test_cancel_again_retries_refunds(
    dbos: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    event = new_event()
    for customer in ("ada", "bob"):
        hold = event.hold(customer, None, 1)["hold"]
        assert checkout(event, hold["id"]) == "purchased"

    refund = event_module.refund_charge
    failing = checkout_id = f"checkout-{hold['id']}"

    def refund_unless_failing(payment_id: str) -> None:
        if payment_id == failing:
            raise TimeoutError("The refund's retries ran out")
        refund(payment_id)

    monkeypatch.setattr(event_module, "refund_charge", refund_unless_failing)
    with pytest.raises(TimeoutError):
        in_mailbox(event.cancel).get_result()
    payment_status = "SELECT status FROM box_office.payments WHERE id = :id"
    assert sql(payment_status, id=checkout_id) == [("charged",)]
    # The other refund may still be running
    count = "SELECT count(*) FROM box_office.payments WHERE status = 'refunded'"
    eventually(lambda: sql(count) == [(1,)])

    failing = ""
    # Only the payment that's left is refunded
    assert in_mailbox(event.cancel).get_result() == 1
    assert sql("SELECT DISTINCT status FROM box_office.payments") == [("refunded",)]
    assert sql("SELECT DISTINCT refunded FROM provider.charges") == [(True,)]


def test_waitlist(dbos: None) -> None:
    event = new_event(row_count=1, seats_per_row=4)
    ada, bob = [event.hold(c, None, 2)["hold"] for c in ("ada", "bob")]
    for customer, count in (("cy", 2), ("dee", 1), ("eve", 2)):
        join(event, customer, count)
    assert line(event) == [("cy", 2), ("dee", 1), ("eve", 2)]
    # Joining again keeps your place
    assert "waitlist" in join(event, "dee", 2)
    assert line(event) == [("cy", 2), ("dee", 2), ("eve", 2)]
    in_mailbox(event.leave_waitlist, "dee").get_result()
    assert line(event) == [("cy", 2), ("eve", 2)]

    # The first in line gets the seats, and nobody else can
    give_back(event, ada["id"])
    eventually(lambda: line(event) == [("eve", 2)])
    assert open_seats(event, "cy") == ["A-1", "A-2"]
    assert event.hold("fay", None, 1)["refused"]["reason"] == "waitlist"

    # A declined card gives seats back too
    assert checkout(event, bob["id"], DECLINED_CARD) == "declined"
    eventually(lambda: line(event) == [])
    assert open_seats(event, "eve") == ["A-3", "A-4"]
    # With nobody in line, anyone can ask for seats again
    assert event.hold("fay", None, 1)["refused"]["reason"] == "seats_unavailable"


def test_waitlist_offer_expires(dbos: None) -> None:
    event = new_event(row_count=1, seats_per_row=2, hold_seconds=3)
    event.hold("ada", None, 2)
    for customer in ("bob", "cy"):
        join(event, customer, 2)
    # Each hold in turn isn't paid for, so the seats go down the line
    for customer, left in (("bob", [("cy", 2)]), ("cy", [])):
        eventually(lambda: open_seats(event, customer) == ["A-1", "A-2"])
        eventually(lambda: line(event) == left)
    eventually(lambda: set(seats(event).values()) == {"available"})


def test_waitlist_shares_out_what_there_is(dbos: None) -> None:
    event = new_event(row_count=1, seats_per_row=4, per_customer_limit=3)
    ada = event.hold("ada", None, 3)["hold"]
    event.hold("bob", None, 1)
    # Bob may have only two more, whatever he asks for
    join(event, "bob", 3)
    join(event, "cy", 3)
    give_back(event, ada["id"])
    eventually(lambda: line(event) == [])
    # Cy wanted three, but there was only one left
    assert open_seats(event, "bob") == ["A-1", "A-2", "A-4"]
    assert open_seats(event, "cy") == ["A-3"]


def test_joining_when_there_are_seats(dbos: None) -> None:
    event = new_event()
    # There's no need to wait
    assert join(event, "ada", 2) == {"waitlist": []}
    assert open_seats(event, "ada") == ["A-1", "A-2"]
    assert join(event, "ada", 2) == {"waitlist": []}
    assert join(event, "ada", 1)["refused"]["reason"] == "limit_exceeded"


def test_waitlist_ends_with_the_sale(dbos: None) -> None:
    for end in ("close_sale", "cancel"):
        event = new_event(row_count=1, seats_per_row=1)
        event.hold("ada", None, 1)
        join(event, "bob", 1)
        assert line(event) == [("bob", 1)]
        in_mailbox(getattr(event, end)).get_result()
        assert line(event) == []
        assert join(event, "bob", 1)["refused"]["reason"] == "not_on_sale"
        assert open_seats(event, "bob") == []


def test_waitlist_joined_by_a_crowd(dbos: None) -> None:
    """Seats come back while people are still joining. Nobody is left waiting for free seats."""
    event = new_event(row_count=1, seats_per_row=10, per_customer_limit=2)
    holds = [event.hold(f"buyer-{n}", None, 2)["hold"] for n in range(5)]
    with ThreadPoolExecutor(10) as pool:
        for n, hold in enumerate(holds):
            pool.submit(join, event, f"waiter-{n}", 2)
            pool.submit(give_back, event, hold["id"])
    eventually(lambda: line(event) == [])
    for n in range(5):
        assert len(open_seats(event, f"waiter-{n}")) == 2


def draw_event(places: int, seconds: int = 60, **spec: Any) -> Event:
    """An event with a presale draw, whose sale hasn't opened."""
    opens_at = datetime.now(timezone.utc) + timedelta(hours=1)
    presale = {"places": places, "seconds": seconds}
    return new_event(**{"opens_at": opens_at, "presale": presale, **spec})


def open_sale(event: Event) -> None:
    in_mailbox(event.open_sale).get_result()


def test_presale_draw(dbos: None) -> None:
    event = draw_event(places=2, seconds=6)
    customers = [f"fan-{n}" for n in range(8)]
    # Entries made all at once wait their turn in the mailbox, and none is lost
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda customer: enter(event, customer), customers))
    assert results == [{"entered": True}] * 8
    assert enter(event, "fan-0") == {"entered": True}  # again, which changes nothing
    assert event.entrants() == customers
    assert event.hold("fan-0", None, 1)["refused"]["reason"] == "not_on_sale"

    open_sale(event)
    assert status(event) == "on_sale"
    draw = event.draw()
    assert draw is not None and draw["status"] == "presale"
    winners = draw["winners"]
    assert len(set(winners)) == 2 and set(winners) < set(customers)
    loser = next(c for c in customers if c not in winners)

    # Only the winners can buy, and the waitlist is no way around that
    assert "hold" in event.hold(winners[0], None, 1)
    for customer in (loser, "stranger"):
        assert event.hold(customer, None, 1)["refused"]["reason"] == "presale"
        assert join(event, customer, 1)["refused"]["reason"] == "presale"
    assert enter(event, "late")["refused"]["reason"] == "draw_closed"

    # Opening the sale again, as its timer will, doesn't hold another draw
    open_sale(event)
    assert (event.draw() or {})["winners"] == winners

    eventually(lambda: (event.draw() or {})["status"] == "over")
    assert sql("SELECT clock_timestamp() >= :t", t=draw["ends_at"]) == [(True,)]
    assert "hold" in event.hold(loser, None, 1)


def test_entering_while_the_winners_are_picked(dbos: None) -> None:
    # An entry is in the draw, or refused: never told it's in, and then left out
    event = draw_event(places=5)
    before = in_mailbox(event.enter_draw, "ada")
    opening = in_mailbox(event.open_sale)
    after = in_mailbox(event.enter_draw, "bob")
    assert before.get_result() == {"entered": True}
    opening.get_result()
    assert after.get_result()["refused"]["reason"] == "draw_closed"
    assert (event.draw() or {})["winners"] == ["ada"]


def test_presale_draw_that_everyone_wins(dbos: None) -> None:
    event = draw_event(places=5)
    enter(event, "ada")
    open_sale(event)
    assert (event.draw() or {})["winners"] == ["ada"]


def test_presale_draw_with_no_entrants(dbos: None) -> None:
    event = draw_event(places=5)
    open_sale(event)
    # There's nobody to keep the seats for
    assert (event.draw() or {})["status"] == "over"
    assert "hold" in event.hold("ada", None, 1)


def test_presale_draw_when_it_is_already_time(dbos: None) -> None:
    # The sale's opening time came while the event was waiting to be created
    event = draw_event(places=5, opens_at=datetime.now(timezone.utc))
    eventually(lambda: status(event) == "on_sale")
    assert (event.draw() or {})["status"] == "over"


def test_presale_ends_with_the_sale(dbos: None) -> None:
    closed, cancelled = draw_event(places=1), draw_event(places=1)
    for event in (closed, cancelled):
        enter(event, "ada")
    open_sale(closed)
    in_mailbox(closed.close_sale).get_result()
    assert (closed.draw() or {})["status"] == "over"
    in_mailbox(cancelled.cancel).get_result()
    assert cancelled.draw() is None
    assert enter(cancelled, "bob")["refused"]["reason"] == "draw_closed"


def test_no_presale_draw(dbos: None) -> None:
    event = new_event()
    assert enter(event, "ada")["refused"]["reason"] == "draw_closed"


def told(event: Event) -> list[str]:
    return [alert["message"] for alert in event.alerts()]


def test_sales_alerts(dbos: None) -> None:
    event = new_event(row_count=1, seats_per_row=10, per_customer_limit=5)

    def buy(customer: str, count: int) -> None:
        hold = event.hold(customer, None, count)["hold"]
        assert checkout(event, hold["id"]) == "purchased"

    buy("ada", 4)
    in_mailbox(event.send_alerts).get_result()
    assert told(event) == []
    # A hold isn't a sale
    waiting = event.hold("bob", None, 1)["hold"]
    in_mailbox(event.send_alerts).get_result()
    assert told(event) == []
    assert checkout(event, waiting["id"]) == "purchased"
    eventually(lambda: told(event) == ["50% sold"])
    buy("cy", 1)
    in_mailbox(event.send_alerts).get_result()
    assert told(event) == ["50% sold"]
    # One sale can reach two milestones
    buy("dee", 4)
    eventually(lambda: told(event) == ["50% sold", "90% sold", "Sold out"])


def test_sales_alerts_are_sent_once(dbos: None) -> None:
    event = new_event(row_count=1, seats_per_row=4)
    holds = [event.hold(f"buyer-{n}", None, 1)["hold"] for n in range(4)]
    checkouts = [start_checkout(event, hold["id"]) for hold in holds]
    assert [c.get_result() for c in checkouts] == ["purchased"] * 4
    # Each sale may have asked for alerts, so wait until none of them are still waiting
    eventually(lambda: len(told(event)) == 3)
    in_mailbox(event.send_alerts).get_result()
    assert told(event) == ["50% sold", "90% sold", "Sold out"]


def test_no_sales_alerts_after_a_cancellation(dbos: None) -> None:
    event = new_event(row_count=1, seats_per_row=4)
    hold = event.hold("ada", None, 1)["hold"]
    assert checkout(event, hold["id"]) == "purchased"
    in_mailbox(event.cancel).get_result()
    sql_now = sql("SELECT count(*) FROM box_office.seats WHERE status = 'sold'")
    assert sql_now == [(1,)]
    assert event._percent_sold() == 0
