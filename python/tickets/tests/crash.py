"""Check out a hold, and crash once its card is charged. Run by test_recovery.py, in a process
of its own: python -m tests.crash EVENT_ID HOLD_ID CARD_TOKEN"""

import os
import sys
from typing import Any

import payments
from event import Event, for_hold
from tests.conftest import configure_dbos, launch_dbos

CRASHED = 42

charge = payments.provider_charge


def charge_and_crash(*args: Any) -> None:
    charge(*args)
    # The provider has the money, but DBOS hasn't recorded the step yet. Skip all cleanup,
    # as a crash would.
    os._exit(CRASHED)


if __name__ == "__main__":
    event_id, hold_id, card_token = sys.argv[1:]
    payments.provider_charge = charge_and_crash
    configure_dbos()
    launch_dbos()
    event = Event.ref(event_id)
    for_hold(event.checkout, hold_id, f"checkout-{hold_id}", card_token).get_result()
