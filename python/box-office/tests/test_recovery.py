"""A crash in the middle of a checkout."""

import subprocess
import sys
from pathlib import Path

from dbos import DBOS

from payments import tokenize_card
from tests.conftest import configure_dbos, launch_dbos, sql
from tests.crash import CRASHED
from tests.test_event import CARD, hold_status, new_event, seats


def test_crash_during_checkout(dbos: None) -> None:
    event = new_event()
    hold = event.hold("ada", None, 2)["hold"]

    # Stop DBOS here, so that the checkout runs in the process that's going to crash
    DBOS.destroy()
    crashed = subprocess.run(
        [sys.executable, "-m", "tests.crash", event.object_id, hold["id"]]
        + [tokenize_card(CARD)],
        cwd=Path(__file__).parent.parent,
        timeout=60,
    )
    assert crashed.returncode == CRASHED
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
