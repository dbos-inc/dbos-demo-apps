"""A stand-in for an external payment provider.

Like a real one, it takes an idempotency key, so charging twice with the same key charges
once. The checkout workflow passes its own workflow ID as the key.

The steps here retry, because a real provider sometimes times out. Retrying is safe: a
charge uses the same key every time, and refunding twice refunds once.
"""

import random
import time
import uuid

import sqlalchemy as sa
from dbos import DBOS

from db import ds

DECLINED_CARD = "4000000000000002"


@DBOS.step(retries_allowed=True, interval_seconds=0.5, max_attempts=5)
def charge_card(
    idempotency_key: str, customer: str, amount_cents: int, card_token: str
) -> dict:
    """Charge a card. Returns {"ok": True, "charge_id": ...} or {"ok": False, "reason": ...}."""
    return provider_charge(idempotency_key, customer, amount_cents, card_token)


# A customer is waiting on a charge, but not on a refund, so refunds keep trying for longer
@DBOS.step(retries_allowed=True, interval_seconds=0.5, max_attempts=10)
def refund_charge(idempotency_key: str) -> None:
    """Refund the charge made with this key, if there is one that isn't refunded yet."""
    provider_refund(idempotency_key)


# ---- The provider ----


def tokenize_card(card: str) -> str:
    """Exchange a card number for a token that stands for it.

    DBOS stores a workflow's arguments in its database, so a checkout is given the token,
    never the number. In a real app the customer's browser would get the token from the
    provider itself, and the number would never reach the app at all."""
    token = f"tok_{uuid.uuid4().hex[:16]}"
    with ds.engine.begin() as c:
        c.execute(
            sa.text("INSERT INTO provider.cards (token, declined) VALUES (:t, :d)"),
            {"t": token, "d": "".join(card.split()) == DECLINED_CARD},
        )
    return token


def provider_charge(
    idempotency_key: str, customer: str, amount_cents: int, card_token: str
) -> dict:
    time.sleep(random.uniform(1.0, 2.0))  # a real payment takes a moment
    with ds.engine.begin() as c:
        declined = c.execute(
            sa.text("SELECT declined FROM provider.cards WHERE token = :token"),
            {"token": card_token},
        ).scalar_one()
        if declined:
            return {"ok": False, "reason": "card_declined"}
        c.execute(
            sa.text(
                "INSERT INTO provider.charges (idempotency_key, id, customer, amount_cents) "
                "VALUES (:key, :id, :customer, :amount) ON CONFLICT (idempotency_key) DO NOTHING"
            ),
            {
                "key": idempotency_key,
                "id": f"ch_{uuid.uuid4().hex[:16]}",
                "customer": customer,
                "amount": amount_cents,
            },
        )
        charge_id = c.execute(
            sa.text("SELECT id FROM provider.charges WHERE idempotency_key = :key"),
            {"key": idempotency_key},
        ).scalar_one()
    return {"ok": True, "charge_id": charge_id}


def provider_refund(idempotency_key: str) -> None:
    time.sleep(random.uniform(0.2, 0.5))
    with ds.engine.begin() as c:
        c.execute(
            sa.text(
                "UPDATE provider.charges SET refunded = TRUE WHERE idempotency_key = :key"
            ),
            {"key": idempotency_key},
        )
