import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from dbos import DBOS

import llm
import scout as scout_module
from scout import (
    FIRST_LOOK,
    MAX_JUDGED,
    MAX_LOOK,
    OVERLAP,
    Scout,
    ScoutIndex,
    seen_key,
    send,
    start_check,
    window_start,
)

NOW = datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc)
DAILY = {"frequency": "daily", "hour": 8, "timezone": "America/Los_Angeles"}
HOURLY = {"frequency": "hourly", "hour": 8, "timezone": "America/Los_Angeles"}


def make_story(story_id, posted_at=NOW - timedelta(hours=3)):
    return {
        "id": story_id,
        "title": f"Story {story_id}",
        "url": None,
        "points": 50,
        "comments": 10,
        "posted_at": posted_at,
    }


class FakeWorld:
    """Stands in for Hacker News and the model."""

    def __init__(self):
        self.stories = [make_story("1"), make_story("2")]
        self.pick = lambda brief, stories: stories
        self.chat = lambda brief, turns: (f"re: {turns[-1]['content']}", brief)
        self.pick_calls = 0

    def pick_stories(self, brief, stories):
        self.pick_calls += 1
        return self.pick(brief, stories)


@pytest.fixture()
def world(monkeypatch, dbos):
    fake = FakeWorld()
    patches = {
        "plan_brief": lambda interest: {
            "name": interest.title(),
            "interest": interest,
            "skip": [],
            "queries": [interest],
        },
        "search_stories": lambda queries, since: list(fake.stories),
        "pick_stories": fake.pick_stories,
        "read_comments": lambda story_id: ["Interesting."],
        "write_entry": lambda brief, story, comments: {
            "story": story,
            "why": "It fits.",
            "discussion": "",
        },
    }
    for name, stub in patches.items():
        monkeypatch.setattr(scout_module, name, stub)
    monkeypatch.setattr(
        llm, "chat", lambda brief, schedule, turns: fake.chat(brief, turns)
    )
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    return fake


def eventually(condition, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if condition():
            return
        time.sleep(0.1)
    raise AssertionError("Condition was never met")


def idle(scout):
    return not DBOS.list_workflows(
        object_name="Scout",
        object_id=scout.object_id,
        status=["ENQUEUED", "PENDING"],
    )


def new_scout(interest="postgres", schedule=DAILY):
    scout = Scout.ref(str(uuid.uuid4()))
    send(scout.start, interest, schedule, NOW).get_result()
    return scout


def ready_scout(interest="postgres"):
    scout = new_scout(interest)
    eventually(lambda: idle(scout))
    return scout


def check(scout, now=NOW):
    result = start_check(scout, now).get_result()
    eventually(lambda: idle(scout))
    return result


def messages(scout, kind):
    all_messages = scout.messages(scout.state.get("message_count", 0), 1000)
    return [m for m in all_messages if m["kind"] == kind]


def reported(scout):
    return [e["story"]["id"] for m in messages(scout, "report") for e in m["entries"]]


def test_new_scout_sets_itself_up(world):
    scout = ready_scout()
    assert scout.state.get("brief")["name"] == "Postgres"
    assert ScoutIndex.has(scout.object_id)
    schedule = DBOS.get_schedule(scout.schedule_name)
    assert schedule["schedule"] == "0 8 * * *"
    assert schedule["cron_timezone"] == "America/Los_Angeles"
    assert schedule["object_id"] == scout.object_id
    # The first check begins right away
    assert reported(scout) == ["1", "2"]


def test_stories_are_reported_once(world):
    scout = ready_scout()
    assert check(scout) == {"looked_at": 0, "sent": 0}
    world.stories.append(make_story("3"))
    assert check(scout) == {"looked_at": 1, "sent": 1}
    assert reported(scout) == ["1", "2", "3"]


def test_rejected_stories_are_judged_once(world):
    world.pick = lambda brief, stories: []
    scout = ready_scout()
    assert world.pick_calls == 1
    check(scout)
    # With nothing new to judge, the model isn't called
    assert world.pick_calls == 1
    assert reported(scout) == []
    assert scout.state.get("message_count", 0) == 0


def test_busy_topics_do_not_crowd_out_stories(world):
    world.stories = [make_story(str(n)) for n in range(MAX_JUDGED + 10)]
    scout = ready_scout()
    assert len(reported(scout)) == MAX_JUDGED
    assert check(scout)["looked_at"] == 10
    assert sorted(reported(scout)) == sorted(s["id"] for s in world.stories)


def test_overlapping_reports_do_not_repeat_stories(world):
    scout = ready_scout()
    stories = [make_story("2"), make_story("3")]
    entries = [{"story": s, "why": "", "discussion": ""} for s in stories]
    # Two checks that both found story 3 file their reports together
    first = send(scout.file_report, NOW, stories, entries)
    second = send(scout.file_report, NOW, stories, entries)
    assert (first.get_result(), second.get_result()) == (1, 0)
    assert reported(scout) == ["1", "2", "3"]


def test_simultaneous_messages_are_all_kept(world):
    scout = ready_scout()
    handles = []
    lock = threading.Lock()

    def say(n):
        handle = send(scout.on_message, f"message {n}", NOW)
        with lock:
            handles.append(handle)

    threads = [threading.Thread(target=say, args=(n,)) for n in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for h in handles:
        h.get_result()

    said = [m["text"] for m in messages(scout, "you")]
    assert sorted(said) == sorted(f"message {n}" for n in range(10))
    # Each message is answered before the next one is read
    assert [m["text"] for m in messages(scout, "scout")] == [f"re: {t}" for t in said]


def test_chat_answers_during_a_check(world):
    scout = ready_scout()
    started, release = threading.Event(), threading.Event()

    def slow_pick(brief, stories):
        started.set()
        release.wait(30)
        return stories

    world.pick = slow_pick
    world.stories.append(make_story("3"))
    running = start_check(scout, NOW)
    try:
        assert started.wait(10)
        send(scout.on_message, "hello", NOW).get_result()
        assert messages(scout, "scout")[-1]["text"] == "re: hello"
        assert running.get_status().status == "PENDING"
        # Asking for another check returns the one that's running
        assert start_check(scout, NOW).workflow_id == running.workflow_id
    finally:
        release.set()
    assert running.get_result() == {"looked_at": 1, "sent": 1}


def test_chat_updates_the_brief(world):
    scout = ready_scout()
    world.chat = lambda brief, turns: ("Done.", {**brief, "skip": ["tutorials"]})
    send(scout.on_message, "Skip tutorials", NOW).get_result()
    assert scout.state.get("brief")["skip"] == ["tutorials"]


def test_failed_reply_is_explained(world, monkeypatch):
    scout = ready_scout()

    def broken(brief, turns):
        raise ConnectionError("model is down")

    world.chat = broken
    send(scout.on_message, "hello", NOW).get_result()
    assert "try again" in messages(scout, "scout")[-1]["text"]
    assert [m["text"] for m in messages(scout, "you")] == ["hello"]


def test_failed_check_leaves_the_gap_for_the_next_one(world):
    scout = ready_scout()
    world.stories.append(make_story("3"))
    before = scout.state.get("last_checked")

    def broken(brief, stories):
        raise ConnectionError("model is down")

    works, world.pick = world.pick, broken
    with pytest.raises(ConnectionError):
        check(scout, NOW + timedelta(hours=1))
    assert scout.state.get("last_checked") == before
    world.pick = works
    check(scout, NOW + timedelta(hours=2))
    assert reported(scout) == ["1", "2", "3"]


def test_scouts_are_isolated(world):
    a, b = ready_scout("postgres"), ready_scout("rust")
    send(a.on_message, "only for a", NOW).get_result()
    assert messages(b, "you") == []
    assert reported(a) == reported(b) == ["1", "2"]


def test_editing_keeps_a_scout_paused(world):
    scout = ready_scout()
    DBOS.pause_schedule(scout.schedule_name)
    brief = {**scout.state.get("brief"), "interest": "Postgres internals"}
    send(scout.edit, brief, HOURLY).get_result()
    schedule = DBOS.get_schedule(scout.schedule_name)
    assert (schedule["schedule"], schedule["status"]) == ("0 * * * *", "PAUSED")
    assert scout.state.get("brief") == brief


def test_scheduled_checks_run_on_their_scout(world):
    scout = ready_scout()
    world.stories.append(make_story("3", datetime.now(timezone.utc)))
    DBOS.trigger_schedule(scout.schedule_name).get_result()
    eventually(lambda: "3" in reported(scout))


def test_delete_during_a_check_leaves_nothing(world):
    scout = ready_scout()
    started, release = threading.Event(), threading.Event()

    def slow_pick(brief, stories):
        started.set()
        release.wait(30)
        return stories

    world.pick = slow_pick
    world.stories.append(make_story("3"))
    running = start_check(scout, NOW)
    try:
        assert started.wait(10)
        send(scout.delete).get_result()
    finally:
        release.set()
    running.get_result()
    eventually(lambda: idle(scout))
    assert scout.state.keys() == []
    assert DBOS.get_schedule(scout.schedule_name) is None
    assert not ScoutIndex.has(scout.object_id)
    # Messages that arrive late are ignored
    send(scout.on_message, "anyone there?", NOW).get_result()
    assert scout.state.keys() == []


def test_old_days_are_forgotten(world):
    long_ago = NOW - timedelta(days=30)
    world.stories = [make_story("old", long_ago), make_story("new")]
    scout = ready_scout()
    keys = scout.state.keys()
    assert seen_key(NOW - timedelta(hours=3)) in keys
    assert seen_key(long_ago) not in keys


def test_window_start():
    assert window_start(None, NOW) == NOW - FIRST_LOOK
    yesterday = NOW - timedelta(days=1)
    assert window_start(yesterday, NOW) == yesterday - OVERLAP
    # After a long time off, look back only so far
    assert window_start(NOW - timedelta(days=60), NOW) == NOW - MAX_LOOK
    # Weekly checks keep the whole overlap
    last_week = NOW - timedelta(days=7)
    assert window_start(last_week, NOW) == last_week - OVERLAP
