"""Crash in the middle of one of an event's workflows. Run by test_recovery.py, in a process
of its own:

    python -m tests.crash checkout EVENT_ID HOLD_ID CARD_TOKEN
    python -m tests.crash offer EVENT_ID HOLD_ID
    python -m tests.crash draw EVENT_ID
"""

import os
import sys
import time
from typing import Any, Callable

import payments
from event import Event, for_hold, in_mailbox
from tests.conftest import configure_dbos, launch_dbos

CRASHED = 42


def crash_after(function: Callable[..., Any]) -> Callable[..., None]:
    def run(*args: Any) -> None:
        function(*args)
        # Skip all cleanup, as a crash would
        os._exit(CRASHED)

    return run


if __name__ == "__main__":
    what, event_id, *rest = sys.argv[1:]
    event = Event.ref(event_id)
    if what == "draw":
        # The winners are picked, but the event doesn't know who they are yet
        Event._from_now = crash_after(Event._from_now)  # type: ignore
        configure_dbos()
        launch_dbos()
        in_mailbox(event.open_sale).get_result()
    elif what == "checkout":
        hold_id, card_token = rest
        # The provider has the money, but DBOS hasn't recorded the step yet
        payments.provider_charge = crash_after(payments.provider_charge)
        configure_dbos()
        launch_dbos()
        for_hold(
            event.checkout, hold_id, f"checkout-{hold_id}", card_token
        ).get_result()
    else:
        [hold_id] = rest
        # The first customer in line has their seats, but is still in line
        Event._take_seats = crash_after(Event._take_seats)  # type: ignore
        configure_dbos()
        launch_dbos()
        for_hold(event.release, hold_id, f"give-back-{hold_id}").get_result()
        time.sleep(30)  # giving the seats back starts the offer, which crashes
