"""Crashes in the middle of a workflow."""

import subprocess
import sys
from pathlib import Path

from dbos import DBOS

from event import in_mailbox
from payments import tokenize_card
from tests.conftest import configure_dbos, eventually, launch_dbos, sql
from tests.crash import CRASHED
from tests.test_event import (
    CARD,
    draw_event,
    enter,
    hold_status,
    line,
    new_event,
    open_seats,
    seats,
    status,
)


def crash(*args: str) -> None:
    """Run tests/crash.py, which crashes."""
    crashed = subprocess.run(
        [sys.executable, "-m", "tests.crash", *args],
        cwd=Path(__file__).parent.parent,
        timeout=60,
    )
    assert crashed.returncode == CRASHED


def test_crash_during_checkout(dbos: None) -> None:
    event = new_event()
    hold = event.hold("ada", None, 2)["hold"]

    # Stop DBOS here, so that the checkout runs in the process that's going to crash
    DBOS.destroy()
    crash("checkout", event.object_id, hold["id"], tokenize_card(CARD))
    # The card is charged, but there are no tickets
    assert hold_status(hold["id"]) == "paying"
    charges = sql("SELECT id, refunded FROM provider.charges")
    assert len(charges) == 1
    assert sql("SELECT count(*) FROM box_office.tickets")[0][0] == 0

    # Starting the app again finishes the checkout, without charging the card again
    configure_dbos()
    launch_dbos()
    checkout = DBOS.retrieve_workflow(f"checkout-{hold['id']}")
    assert checkout.get_result() == "purchased"
    assert sql("SELECT id, refunded FROM provider.charges") == charges
    assert sql("SELECT charge_id FROM box_office.payments") == [(charges[0].id,)]
    assert sql("SELECT seat_id FROM box_office.tickets ORDER BY seat_id") == [
        ("A-1",),
        ("A-2",),
    ]
    assert [s for s, status in sorted(seats(event).items()) if status == "sold"] == [
        "A-1",
        "A-2",
    ]


def test_crash_during_offer(dbos: None) -> None:
    event = new_event(row_count=1, seats_per_row=4)
    hold = event.hold("ada", None, 2)["hold"]
    event.hold("bob", None, 2)
    for customer in ("cy", "dee"):
        in_mailbox(event.join_waitlist, customer, 2).get_result()

    DBOS.destroy()
    crash("offer", event.object_id, hold["id"])
    # The first in line has their seats, but the crash came before they were taken off the line
    assert open_seats(event, "cy") == ["A-1", "A-2"]

    # Starting the app again finishes the offer, without holding more seats for the same person
    configure_dbos()
    launch_dbos()
    eventually(lambda: line(event) == [("dee", 2)])
    assert open_seats(event, "cy") == ["A-1", "A-2"]
    assert open_seats(event, "dee") == []


def test_crash_during_draw(dbos: None) -> None:
    event = draw_event(places=5)
    for n in range(20):
        enter(event, f"fan-{n}")

    DBOS.destroy()
    crash("draw", event.object_id)

    # The winners have been picked, but the sale isn't open
    assert status(event) == "draft"
    query = (
        "SELECT workflow_uuid, output FROM dbos.operation_outputs "
        "WHERE function_name LIKE '%pick_winners'"
    )
    [picked] = sql(query)

    # Starting the app again opens the sale, with the same winners
    configure_dbos()
    launch_dbos()
    eventually(lambda: status(event) == "on_sale")
    assert sql(query) == [picked]
    steps = DBOS.list_workflow_steps(picked.workflow_uuid)
    [winners] = [
        step["output"]
        for step in steps
        if step["function_name"].endswith("pick_winners")
    ]
    assert len(winners) == 5
    assert (event.draw() or {})["winners"] == winners
