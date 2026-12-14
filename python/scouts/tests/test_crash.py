import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

APP = Path(__file__).parent / "crash_app.py"


def run(phase, database_url, crash_at=""):
    root = str(APP.parent.parent)
    env = {**os.environ, "PYTHONPATH": root, "CRASH_AT": crash_at}
    return subprocess.run(
        [sys.executable, str(APP), phase, database_url],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )


@pytest.mark.parametrize(
    "point", ["search", "pick", "write", "before saving", "after saving"]
)
def test_a_crash_never_loses_or_repeats_a_report(point, database_url):
    crashed = run("begin", database_url, crash_at=point)
    assert crashed.returncode == 99, crashed.stderr
    recovered = run("recover", database_url)
    assert recovered.returncode == 0, recovered.stderr
    assert json.loads(recovered.stdout.splitlines()[-1]) == {
        "reports": [["1", "2", "3"]],
        "seen": ["1", "2", "3"],
        "statuses": ["SUCCESS"],
    }
