"""The box office's tables, and the datasource that reads and writes them.

The tables live in the same Postgres database as DBOS's own system tables. That lets a
transaction that changes these tables also enqueue a workflow, with DBOS's
dbos.enqueue_workflow SQL function, so both commit or neither does.
"""

import os

import sqlalchemy as sa
from dbos import SQLAlchemyDatasource

DATABASE_URL = os.environ.get(
    "DBOS_DATABASE_URL", "postgresql+psycopg://postgres:dbos@localhost:5432/box_office"
)

SCHEMA = """
CREATE SCHEMA IF NOT EXISTS box_office;

CREATE TABLE IF NOT EXISTS box_office.events (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    venue               TEXT NOT NULL,
    starts_at           TIMESTAMPTZ NOT NULL,
    status              TEXT NOT NULL CHECK (status IN ('draft', 'on_sale', 'closed', 'cancelled')),
    price_cents         INT NOT NULL,
    row_count           INT NOT NULL,
    seats_per_row       INT NOT NULL,
    hold_seconds        INT NOT NULL,
    per_customer_limit  INT NOT NULL,
    opens_at            TIMESTAMPTZ,
    closes_at           TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- A held or sold seat names the hold that took it.
CREATE TABLE IF NOT EXISTS box_office.seats (
    event_id    TEXT NOT NULL REFERENCES box_office.events (id),
    id          TEXT NOT NULL,
    row_label   TEXT NOT NULL,
    row_index   INT NOT NULL,
    number      INT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('available', 'held', 'sold')),
    hold_id     TEXT,
    PRIMARY KEY (event_id, id)
);
CREATE INDEX IF NOT EXISTS seats_available
    ON box_office.seats (event_id, row_index, number) WHERE status = 'available';
CREATE INDEX IF NOT EXISTS seats_by_hold ON box_office.seats (hold_id) WHERE hold_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS box_office.holds (
    id          TEXT PRIMARY KEY,
    event_id    TEXT NOT NULL REFERENCES box_office.events (id),
    customer    TEXT NOT NULL,
    seats       TEXT[] NOT NULL,
    status      TEXT NOT NULL CHECK (status IN
                    ('held', 'paying', 'purchased', 'expired', 'released', 'declined', 'cancelled')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    expires_at  TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS holds_by_event ON box_office.holds (event_id, status);

-- Seats each customer holds or has bought, per event, so the limit is one atomic check.
CREATE TABLE IF NOT EXISTS box_office.allocations (
    event_id    TEXT NOT NULL REFERENCES box_office.events (id),
    customer    TEXT NOT NULL,
    seats       INT NOT NULL CHECK (seats >= 0),
    PRIMARY KEY (event_id, customer)
);

CREATE TABLE IF NOT EXISTS box_office.payments (
    id            TEXT PRIMARY KEY,
    event_id      TEXT NOT NULL REFERENCES box_office.events (id),
    hold_id       TEXT NOT NULL UNIQUE REFERENCES box_office.holds (id),
    customer      TEXT NOT NULL,
    amount_cents  INT NOT NULL,
    charge_id     TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('charged', 'refunded')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    refunded_at   TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS box_office.tickets (
    id          TEXT PRIMARY KEY,
    event_id    TEXT NOT NULL REFERENCES box_office.events (id),
    seat_id     TEXT NOT NULL,
    customer    TEXT NOT NULL,
    payment_id  TEXT NOT NULL REFERENCES box_office.payments (id),
    status      TEXT NOT NULL CHECK (status IN ('valid', 'refunded')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
-- The last line of defense: no seat is ever sold twice.
CREATE UNIQUE INDEX IF NOT EXISTS one_valid_ticket_per_seat
    ON box_office.tickets (event_id, seat_id) WHERE status = 'valid';
CREATE INDEX IF NOT EXISTS tickets_by_customer ON box_office.tickets (customer, created_at);

-- Stands in for an external payment provider, which remembers cards and idempotency keys.
CREATE SCHEMA IF NOT EXISTS provider;
CREATE TABLE IF NOT EXISTS provider.cards (
    token     TEXT PRIMARY KEY,
    declined  BOOLEAN NOT NULL
);
CREATE TABLE IF NOT EXISTS provider.charges (
    idempotency_key  TEXT PRIMARY KEY,
    id               TEXT NOT NULL UNIQUE,
    customer         TEXT NOT NULL,
    amount_cents     INT NOT NULL,
    refunded         BOOLEAN NOT NULL DEFAULT FALSE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
"""


def ensure_database(database_url: str) -> None:
    """Create the database if it doesn't exist yet."""
    url = sa.make_url(database_url)
    engine = sa.create_engine(
        url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    try:
        with engine.connect() as c:
            exists = c.execute(
                sa.text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": url.database},
            ).scalar()
            if not exists:
                c.execute(sa.text(f'CREATE DATABASE "{url.database}"'))
    finally:
        engine.dispose()


def create_tables(database_url: str) -> None:
    engine = sa.create_engine(database_url)
    try:
        with engine.begin() as c:
            # One process at a time, so concurrent starts don't race on CREATE IF NOT EXISTS
            c.execute(
                sa.text("SELECT pg_advisory_xact_lock(hashtext('box_office.schema'))")
            )
            c.exec_driver_sql(SCHEMA)
    finally:
        engine.dispose()


ensure_database(DATABASE_URL)
create_tables(DATABASE_URL)
ds = SQLAlchemyDatasource.create(
    DATABASE_URL, engine_kwargs={"pool_size": 20, "max_overflow": 10}
)
