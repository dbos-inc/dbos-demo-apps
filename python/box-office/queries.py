"""Reads of the box office's tables, for the API. They're plain SQL, like any other code's
reads of these tables would be: an Event object is only needed to change them."""

from typing import Any, Optional

import sqlalchemy as sa

from db import ds

_SUMMARY = """
    SELECT e.id, e.name, e.venue, e.starts_at, e.status, e.price_cents, e.row_count,
           e.seats_per_row, e.hold_seconds, e.per_customer_limit, e.opens_at, e.closes_at,
           e.created_at,
           count(*) FILTER (WHERE s.status = 'available') AS available,
           count(*) FILTER (WHERE s.status = 'held') AS held,
           count(*) FILTER (WHERE s.status = 'sold') AS sold
    FROM box_office.events e LEFT JOIN box_office.seats s ON s.event_id = e.id
"""


def _summary(row: Any) -> dict[str, Any]:
    event = dict(row)
    event["counts"] = {k: event.pop(k) for k in ("available", "held", "sold")}
    return event


def _hold(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "event_id": row["event_id"],
        "customer": row["customer"],
        "seats": list(row["seats"]),
        "status": row["status"],
        "amount_cents": row["amount_cents"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
    }


_HOLD = """
    SELECT h.id, h.event_id, h.customer, h.seats, h.status, h.created_at, h.expires_at,
           cardinality(h.seats) * e.price_cents AS amount_cents
    FROM box_office.holds h JOIN box_office.events e ON e.id = h.event_id
"""

_TICKET = """
    SELECT t.id, t.event_id, e.name AS event_name, t.seat_id AS seat, t.customer, t.status,
           t.created_at
    FROM box_office.tickets t JOIN box_office.events e ON e.id = t.event_id
"""


@ds.transaction(isolation_level="READ COMMITTED")
def list_events() -> list[dict[str, Any]]:
    rows = ds.sql_session().execute(
        sa.text(_SUMMARY + " GROUP BY e.id ORDER BY e.starts_at, e.created_at")
    )
    return [_summary(r) for r in rows.mappings()]


@ds.transaction(isolation_level="READ COMMITTED")
def get_event(event_id: str, with_seats: bool = True) -> Optional[dict[str, Any]]:
    s = ds.sql_session()
    row = (
        s.execute(
            sa.text(_SUMMARY + " WHERE e.id = :id GROUP BY e.id"), {"id": event_id}
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return None
    event = _summary(row)
    if with_seats:
        seats = s.execute(
            sa.text("""
                SELECT s.id, s.row_label AS row, s.number, s.status, h.customer
                FROM box_office.seats s LEFT JOIN box_office.holds h ON h.id = s.hold_id
                WHERE s.event_id = :id ORDER BY s.row_index, s.number
                """),
            {"id": event_id},
        )
        event["seats"] = [dict(r) for r in seats.mappings()]
        # Hold expiry times come from the database's clock, so countdowns use it too
        event["server_time"] = s.execute(
            sa.text("SELECT clock_timestamp()")
        ).scalar_one()
    return event


@ds.transaction(isolation_level="READ COMMITTED")
def get_hold(hold_id: str) -> Optional[dict[str, Any]]:
    row = (
        ds.sql_session()
        .execute(sa.text(_HOLD + " WHERE h.id = :id"), {"id": hold_id})
        .mappings()
        .one_or_none()
    )
    return _hold(row) if row is not None else None


@ds.transaction(isolation_level="READ COMMITTED")
def open_holds(event_id: str, customer: str) -> list[dict[str, Any]]:
    rows = ds.sql_session().execute(
        sa.text(
            _HOLD + " WHERE h.event_id = :event AND h.customer = :customer "
            "AND h.status IN ('held', 'paying') ORDER BY h.created_at"
        ),
        {"event": event_id, "customer": customer},
    )
    return [_hold(r) for r in rows.mappings()]


@ds.transaction(isolation_level="READ COMMITTED")
def hold_tickets(hold_id: str) -> list[dict[str, Any]]:
    rows = ds.sql_session().execute(
        sa.text(
            _TICKET + " JOIN box_office.payments p ON p.id = t.payment_id "
            "WHERE p.hold_id = :hold ORDER BY t.seat_id"
        ),
        {"hold": hold_id},
    )
    return [dict(r) for r in rows.mappings()]


@ds.transaction(isolation_level="READ COMMITTED")
def customer_tickets(customer: str) -> list[dict[str, Any]]:
    rows = ds.sql_session().execute(
        sa.text(
            _TICKET
            + " WHERE t.customer = :customer ORDER BY t.created_at DESC, t.seat_id"
        ),
        {"customer": customer},
    )
    return [dict(r) for r in rows.mappings()]


@ds.transaction(isolation_level="READ COMMITTED")
def event_sales(event_id: str) -> list[dict[str, Any]]:
    rows = ds.sql_session().execute(
        sa.text("""
            SELECT p.id, p.customer, h.seats, p.amount_cents, p.status, p.created_at,
                   p.refunded_at
            FROM box_office.payments p JOIN box_office.holds h ON h.id = p.hold_id
            WHERE p.event_id = :id ORDER BY p.created_at DESC LIMIT 50
            """),
        {"id": event_id},
    )
    return [{**dict(r), "seats": list(r["seats"])} for r in rows.mappings()]
