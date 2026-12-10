import os
import time
from typing import Any, Callable

import pytest

# The box office's tables and DBOS's system tables share one database. Point the app at the
# test database before anything imports db.py, which connects when it's imported.
TEST_DATABASE_URL = os.environ.get(
    "DBOS_TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:dbos@localhost:5432/box_office_test",
)
os.environ["DBOS_DATABASE_URL"] = TEST_DATABASE_URL

import sqlalchemy as sa  # noqa: E402
from dbos import DBOS, DBOSConfig  # noqa: E402

from db import ds  # noqa: E402
from event import register_queues  # noqa: E402

TABLES = (
    "box_office.tickets, box_office.payments, box_office.allocations, box_office.holds, "
    "box_office.seats, box_office.events, provider.charges, provider.cards"
)


def configure_dbos() -> None:
    config: DBOSConfig = {
        "name": "box-office",
        "system_database_url": TEST_DATABASE_URL,
        "application_version": "0.1.0",
    }
    DBOS(config=config)


def launch_dbos() -> None:
    DBOS.launch()
    register_queues()


@pytest.fixture()
def dbos():
    DBOS.destroy()
    configure_dbos()
    DBOS.reset_system_database(truncate=True)
    # The reset ends every other connection to the database, the datasource's pooled ones too
    ds.engine.dispose()
    with ds.engine.begin() as c:
        c.execute(sa.text(f"TRUNCATE {TABLES}"))
    launch_dbos()
    yield
    DBOS.destroy()


def eventually(check: Callable[[], Any], timeout: float = 20.0) -> Any:
    """Wait for check() to return something true, and return it."""
    deadline = time.monotonic() + timeout
    while True:
        result = check()
        if result:
            return result
        if time.monotonic() > deadline:
            raise AssertionError(f"Timed out waiting for {check}")
        time.sleep(0.1)


def sql(query: str, **params: Any) -> list[Any]:
    with ds.engine.connect() as c:
        return list(c.execute(sa.text(query), params).all())
