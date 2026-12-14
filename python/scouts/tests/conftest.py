import os

import pytest
from dbos import DBOS, DBOSConfig

from scout import register_queues


@pytest.fixture()
def database_url(tmp_path):
    return os.environ.get("DBOS_TEST_DATABASE_URL", f"sqlite:///{tmp_path}/test.sqlite")


@pytest.fixture()
def dbos(database_url):
    DBOS.destroy()
    config: DBOSConfig = {
        "name": "scouts",
        "system_database_url": database_url,
        "application_version": "0.1.0",
    }
    DBOS(config=config)
    DBOS.reset_system_database(truncate=True)
    DBOS.launch()
    register_queues()
    yield
    DBOS.destroy()
