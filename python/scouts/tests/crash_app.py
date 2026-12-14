"""Run by test_crash.py: checks for stories, killing its own process at CRASH_AT."""

import json
import os
import sys
import time
from datetime import datetime, timezone

from dbos import DBOS

import scout as scout_module
from scout import Scout, find_stories_now, register_queues

NOW = datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc)
STORIES = [
    {"id": i, "title": i, "url": None, "points": 9, "comments": 0, "posted_at": NOW}
    for i in ("1", "2", "3")
]


def crash_if(point):
    if os.environ.get("CRASH_AT") == point:
        os._exit(99)


@DBOS.step()
def search_stories(queries, since):
    crash_if("search")
    return STORIES


@DBOS.step()
def pick_stories(brief, stories):
    crash_if("pick")
    return stories


@DBOS.step()
def read_comments(story_id):
    return []


@DBOS.step()
def write_entry(brief, story, comments):
    if story["id"] == "2":
        crash_if("write")
    return {"story": story, "why": "", "discussion": ""}


def report_updates(*args):
    crash_if("before saving")
    return real_report_updates(*args)


@DBOS.step()
def forget_old_days(self, now):
    crash_if("after saving")


real_report_updates = scout_module.report_updates
for stub in (search_stories, pick_stories, read_comments, write_entry, report_updates):
    setattr(scout_module, stub.__name__, stub)
Scout.forget_old_days = forget_old_days

DBOS(
    config={
        "name": "scouts",
        "system_database_url": sys.argv[2],
        "application_version": "0.1.0",
    }
)
if sys.argv[1] == "begin":
    DBOS.reset_system_database(truncate=True)
DBOS.launch()
register_queues()

scout = Scout.ref("crashy")
if sys.argv[1] == "begin":
    brief = {"name": "x", "interest": "x", "skip": [], "queries": ["x"]}
    scout.state.set("brief", brief)
    find_stories_now(scout, NOW)

deadline = time.time() + 30
while time.time() < deadline:
    if not DBOS.list_workflows(status=["ENQUEUED", "PENDING"]):
        break
    time.sleep(0.2)

print(
    json.dumps(
        {
            "reports": [
                [e["story"]["id"] for e in m["entries"]]
                for m in scout.messages(scout.state.get("message_count", 0), 100)
            ],
            "seen": scout.state.get("seen:2026-12-07"),
            "statuses": sorted({w.status for w in DBOS.list_workflows()}),
        }
    )
)
DBOS.destroy()
