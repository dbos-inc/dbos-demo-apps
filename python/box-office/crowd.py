"""A crowd of simulated buyers, to sell an event out in a few seconds.

The crowd isn't part of the box office. Its buyers call the Event object just as the HTTP API
does, and compete with each other, and with you, for the seats that are left.
"""

import random
import threading
import time
from typing import Optional
from uuid import uuid4

from event import Event, for_hold
from payments import DECLINED_CARD, tokenize_card

BUYERS_AT_ONCE = 30
CARD = "4242 4242 4242 4242"
# How long the crowd hangs around once it can't find seats, in case any come back. It takes a
# declined card about this long to give its seats back.
PATIENCE_SECONDS = 5.0
# When a buyer who changes their mind does so. It's long enough after the event sells out
# that the crowd has left, so that the seats they give back go to someone else.
SECOND_THOUGHTS_SECONDS = (20.0, 40.0)


def send(event: Event, limit: int) -> list[threading.Thread]:
    """Send buyers after every seat that's left, without waiting for them to finish."""
    buyers = [
        threading.Thread(target=_buy_until_gone, args=(event, limit), daemon=True)
        for _ in range(BUYERS_AT_ONCE)
    ]
    for buyer in buyers:
        buyer.start()
    return buyers


def _buy_until_gone(event: Event, limit: int) -> None:
    """Be one buyer after another, until there's nothing left to buy."""
    give_up_at = time.monotonic() + PATIENCE_SECONDS
    while time.monotonic() < give_up_at:
        customer = f"crowd-{uuid4().hex[:6]}"
        result = event.hold(customer, None, random.randint(1, min(4, limit)))
        if _reason(result) == "seats_unavailable":
            result = event.hold(customer, None, 1)
        reason = _reason(result)
        if reason is None:
            _decide(event, result["hold"]["id"])
            give_up_at = time.monotonic() + PATIENCE_SECONDS
        elif reason == "seats_unavailable":
            time.sleep(0.5)
        else:
            return  # the sale is over, or there's a waitlist: the crowd doesn't wait in line


def _reason(result: dict) -> Optional[str]:
    return result["refused"]["reason"] if "refused" in result else None


def _decide(event: Event, hold_id: str) -> None:
    time.sleep(random.uniform(0.5, 2))
    action = random.choices(
        ["buy", "be declined", "change their mind", "walk away"], [75, 10, 10, 5]
    )[0]
    if action == "buy" or action == "be declined":
        card = CARD if action == "buy" else DECLINED_CARD
        for_hold(
            event.checkout, hold_id, f"checkout-{hold_id}", tokenize_card(card)
        ).get_result()
    elif action == "change their mind":
        for_hold(
            event.release,
            hold_id,
            f"give-back-{hold_id}",
            delay_seconds=random.uniform(*SECOND_THOUGHTS_SECONDS),
        )
    # One who walks away lets their hold expire
