"""A crowd of simulated buyers, to sell an event out in a few seconds. Before the sale opens,
they enter the presale draw instead.

The crowd isn't part of the box office. Its buyers call the Event object just as the HTTP API
does, and compete with each other, and with you, for the seats that are left.
"""

import random
import threading
import time
from typing import Optional
from uuid import uuid4

from event import Event, for_hold, in_mailbox
from payments import DECLINED_CARD, tokenize_card

BUYERS_AT_ONCE = 30
CARD = "4242 4242 4242 4242"
# What the names of everyone in the crowd start with
NAME = "crowd-"
# Number codes that a random name mustn't contain: hate symbols (88, 1488), 1312, and the
# ones people snigger at (69, 420, 8008).
UNLUCKY = ("88", "1312", "69", "420", "8008")
# How long the crowd hangs around once it can't find seats, in case any come back. It takes a
# declined card about this long to give its seats back.
PATIENCE_SECONDS = 5.0
# When a buyer who changes their mind does so. It's long enough after the event sells out
# that the crowd has left, so that the seats they give back go to someone else.
SECOND_THOUGHTS_SECONDS = (20.0, 40.0)


def send(event: Event, limit: int) -> list[threading.Thread]:
    """Send buyers after every seat that's left, without waiting for them to finish. If it's
    time for the presale draw, they enter that, and during the presale, only its winners buy.
    """
    draw = event.draw()
    if draw is not None and draw["status"] == "open":
        buyers = [
            threading.Thread(
                target=in_mailbox, args=(event.enter_draw, _new_name()), daemon=True
            )
            for _ in range(BUYERS_AT_ONCE)
        ]
    elif draw is not None and draw["status"] == "presale":
        buyers = [
            threading.Thread(target=_buy, args=(event, limit, winner), daemon=True)
            for winner in draw["winners"]
            if winner.startswith(NAME)
        ]
    else:
        buyers = [
            threading.Thread(target=_buy_until_gone, args=(event, limit), daemon=True)
            for _ in range(BUYERS_AT_ONCE)
        ]
    for buyer in buyers:
        buyer.start()
    return buyers


def _new_name() -> str:
    while True:
        suffix = uuid4().hex[:6]
        if not any(code in suffix for code in UNLUCKY):
            return f"{NAME}{suffix}"


def _buy(event: Event, limit: int, customer: str) -> Optional[str]:
    """Hold a few seats, and decide what to do with them. Returns the reason if refused."""
    result = event.hold(customer, None, random.randint(1, min(4, limit)))
    if _reason(result) == "seats_unavailable":
        result = event.hold(customer, None, 1)
    reason = _reason(result)
    if reason is None:
        _decide(event, result["hold"]["id"])
    return reason


def _buy_until_gone(event: Event, limit: int) -> None:
    """Be one buyer after another, until there's nothing left to buy."""
    give_up_at = time.monotonic() + PATIENCE_SECONDS
    while time.monotonic() < give_up_at:
        reason = _buy(event, limit, _new_name())
        if reason is None:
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
