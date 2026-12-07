"""A scout is a durable object: an agent that watches Hacker News for one topic."""

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, TypedDict

import httpx
from dbos import DBOS, DurableObject, SetEnqueueOptions, WorkflowHandle

import llm
from hn import Story, read_comments, search_stories
from llm import Brief, Entry, pick_stories, plan_brief, write_entry

# Methods that change a scout's state run in its mailbox, one at a time
MAILBOX = "scout-mailbox"
# Checks are slow and only read state, so they run on their own queue and never hold up chat
RESEARCH = "scout-research"

# How far back a check looks
FIRST_LOOK = timedelta(days=7)
OVERLAP = timedelta(hours=48)  # catches stories that take off late
MAX_LOOK = timedelta(days=9)  # a week between checks, plus the overlap

# The most stories to judge in one check. The rest wait for the next one.
MAX_JUDGED = 40

CHAT_HISTORY = 20


class Schedule(TypedDict):
    frequency: str  # a key of CRONS
    hour: int
    timezone: str


CRONS = {
    "hourly": "0 * * * *",
    "daily": "0 {hour} * * *",
    "weekdays": "0 {hour} * * 1-5",
    "weekly": "0 {hour} * * 1",
}


def register_queues() -> None:
    # Each partition is one scout, so each scout does one thing at a time on each queue
    DBOS.register_queue(MAILBOX, partition_concurrency=1, polling_interval_sec=0.1)
    DBOS.register_queue(RESEARCH, partition_concurrency=1, worker_concurrency=5)


def send(method: Any, *args: Any) -> WorkflowHandle[Any]:
    """Put a method call in its scout's mailbox."""
    with SetEnqueueOptions(queue_partition_key=method.__self__.object_id):
        return DBOS.enqueue_workflow(MAILBOX, method, *args)


def start_check(scout: "Scout", now: datetime) -> WorkflowHandle[Any]:
    """Check for stories now. If a requested check is already waiting or running, return it."""
    with SetEnqueueOptions(
        queue_partition_key=scout.object_id,
        deduplication_id=f"check:{scout.object_id}",
        duplication_policy="return-existing",
    ):
        return DBOS.enqueue_workflow(RESEARCH, scout.check, now, None)


@DBOS.durable_object("Scout")
class Scout(DurableObject):
    """
    State:
        brief               what to look for
        schedule            when to check
        last_checked        when the last finished check began
        seen:YYYY-MM-DD     IDs of stories already judged, by the day they were posted
        message:NNNNNN      one report or chat message
        message_count       the next message's number
        read_count          how many messages the user has read
    """

    @property
    def schedule_name(self) -> str:
        return f"scout-{self.object_id}"

    # ---- Methods that run in the mailbox ----

    @DBOS.workflow()
    def start(self, interest: str, schedule: Schedule, now: datetime) -> None:
        """Set up a new scout and begin its first check."""
        ScoutIndex.add(self.object_id, now)
        # Start from the user's own words, so the scout works even if planning fails
        brief = Brief(name="New scout", interest=interest, skip=[], queries=[interest])
        self.state.set_many({"brief": brief, "schedule": schedule})
        self._create_schedule(schedule)
        self.state.set("brief", plan_brief(interest))
        start_check(self, now)

    @DBOS.workflow()
    def file_report(
        self, checked_at: datetime, stories: list[Story], entries: list[Entry]
    ) -> int:
        """Save what a check found. Returns how many stories were reported."""
        me = self.state.get_many(
            ["brief", "last_checked", "message_count", *seen_keys(stories)]
        )
        if "brief" not in me:
            return 0  # this scout was deleted during the check
        seen = seen_ids(me)
        entries = [e for e in entries if e["story"]["id"] not in seen]
        # The report and the stories it covers are saved in one transaction,
        # so no crash can make a scout repeat a story or lose one
        self.state.set_many(report_updates(me, checked_at, stories, entries))
        self.forget_old_days(checked_at)
        if entries:
            self.post_to_slack(me["brief"]["name"], entries)
        return len(entries)

    @DBOS.workflow()
    def on_message(self, text: str, now: datetime) -> None:
        """Reply to the user and update the brief if they ask."""
        me = self.state.get_many(["brief", "message_count"])
        if "brief" not in me:
            return
        count = me.get("message_count", 0)
        question = {"id": DBOS.workflow_id, "kind": "you", "text": text, "at": now}
        self.state.set_many(message_updates(count, question))
        try:
            reply, brief = self.think(count + 1)
        except Exception as e:
            DBOS.logger.error(f"Scout {self.object_id} could not reply: {e}")
            reply = "Sorry, I couldn't come up with a reply. Please try again."
            brief = me["brief"]
        answer = {
            "id": f"{DBOS.workflow_id}-reply",
            "kind": "scout",
            "text": reply,
            "at": now,
        }
        self.state.set_many({**message_updates(count + 1, answer), "brief": brief})

    @DBOS.workflow()
    def edit(self, brief: Brief, schedule: Schedule) -> None:
        """Change the brief or the schedule."""
        me = self.state.get_many(["brief", "schedule"])
        if "brief" not in me:
            return
        self.state.set_many({"brief": brief, "schedule": schedule})
        if schedule != me["schedule"]:
            current = DBOS.get_schedule(self.schedule_name)
            DBOS.delete_schedule(self.schedule_name)
            self._create_schedule(schedule)
            if current is not None and current["status"] == "PAUSED":
                DBOS.pause_schedule(self.schedule_name)

    @DBOS.workflow()
    def delete(self) -> None:
        """Stop everything this scout does and forget everything it knows."""
        DBOS.delete_schedule(self.schedule_name)
        for waiting in DBOS.list_workflows(
            object_name=self.object_name,
            object_id=self.object_id,
            status=["ENQUEUED", "DELAYED"],
        ):
            DBOS.cancel_workflow(waiting.workflow_id)
        self.state.clear_all()
        ScoutIndex.remove(self.object_id)

    # ---- Methods that run on the research queue ----

    @DBOS.workflow()
    def check(self, scheduled_at: datetime, context: Any) -> Optional[dict[str, int]]:
        """Look for new stories. Reads state but leaves changing it to file_report."""
        now = scheduled_at.astimezone(timezone.utc)
        me = self.state.get_many(["brief", "last_checked"])
        if "brief" not in me:
            return None  # this scout was deleted
        brief: Brief = me["brief"]
        stories = search_stories(
            brief["queries"], window_start(me.get("last_checked"), now)
        )
        seen = seen_ids(self.state.get_many(seen_keys(stories)))
        fresh = [s for s in stories if s["id"] not in seen][:MAX_JUDGED]
        picks = pick_stories(brief, fresh) if fresh else []
        entries = [write_entry(brief, s, read_comments(s["id"])) for s in picks]
        send(self.file_report, now, fresh, entries)
        return {"looked_at": len(fresh), "sent": len(entries)}

    # ---- Steps and helpers ----

    @DBOS.step(retries_allowed=True)
    def think(self, message_count: int) -> tuple[str, Brief]:
        # State read inside a step isn't checkpointed, so chat history
        # doesn't get copied into every workflow that uses it
        turns = [to_turn(m) for m in self.messages(message_count, CHAT_HISTORY)]
        return llm.chat(self.state.get("brief"), self.state.get("schedule"), turns)

    @DBOS.step()
    def forget_old_days(self, now: datetime) -> None:
        # Checks never look back this far again, so these stories can't come back
        cutoff = seen_key(now - MAX_LOOK - timedelta(days=1))
        for key in self.state.keys():
            if key.startswith("seen:") and key < cutoff:
                self.state.clear(key)

    @DBOS.step()
    def post_to_slack(self, name: str, entries: list[Entry]) -> None:
        url = os.environ.get("SLACK_WEBHOOK_URL")
        if not url:
            return
        try:
            text = slack_text(name, entries)
            httpx.post(url, json={"text": text}, timeout=5).raise_for_status()
        except httpx.HTTPError as e:
            # Reports are always in the app, so don't let Slack hold up the mailbox
            DBOS.logger.error(f"Could not post to Slack: {type(e).__name__}")

    def messages(self, count: int, limit: int) -> list[dict[str, Any]]:
        keys = [message_key(n) for n in range(max(0, count - limit), count)]
        found = self.state.get_many(keys)
        return [found[k] for k in keys if k in found]

    def _create_schedule(self, schedule: Schedule) -> None:
        DBOS.create_schedule(
            schedule_name=self.schedule_name,
            workflow_fn=self.check,
            schedule=CRONS[schedule["frequency"]].format(hour=schedule["hour"]),
            cron_timezone=schedule["timezone"],
            queue_name=RESEARCH,
            queue_partition_key=self.object_id,
        )


@DBOS.durable_object("ScoutIndex")
class ScoutIndex(DurableObject):
    """Lists every scout, with one key per scout so that no two writers conflict."""

    @classmethod
    def all(cls) -> dict[str, datetime]:
        state = cls.ref("default").state
        return state.get_many(state.keys())

    @classmethod
    def has(cls, scout_id: str) -> bool:
        return cls.ref("default").state.get(scout_id) is not None

    @classmethod
    def add(cls, scout_id: str, created_at: datetime) -> None:
        cls.ref("default").state.set(scout_id, created_at)

    @classmethod
    def remove(cls, scout_id: str) -> None:
        cls.ref("default").state.clear(scout_id)


def window_start(last_checked: Optional[datetime], now: datetime) -> datetime:
    """The earliest posting time a check should search."""
    if last_checked is None:
        return now - FIRST_LOOK
    return max(last_checked - OVERLAP, now - MAX_LOOK)


def seen_key(posted_at: datetime) -> str:
    return f"seen:{posted_at.astimezone(timezone.utc):%Y-%m-%d}"


def seen_keys(stories: list[Story]) -> list[str]:
    return sorted({seen_key(s["posted_at"]) for s in stories})


def seen_ids(state: dict[str, Any]) -> set[str]:
    return {i for k, ids in state.items() if k.startswith("seen:") for i in ids}


def message_key(number: int) -> str:
    return f"message:{number:06d}"


def message_updates(count: int, message: dict[str, Any]) -> dict[str, Any]:
    return {message_key(count): message, "message_count": count + 1}


def report_updates(
    me: dict[str, Any],
    checked_at: datetime,
    stories: list[Story],
    entries: list[Entry],
) -> dict[str, Any]:
    """The state changes that record a finished check."""
    updates: dict[str, Any] = {
        "last_checked": max(checked_at, me.get("last_checked", checked_at))
    }
    for key in seen_keys(stories):
        ids = {s["id"] for s in stories if seen_key(s["posted_at"]) == key}
        updates[key] = sorted(ids | set(me.get(key, [])))
    if entries:
        report = {
            "id": DBOS.workflow_id,
            "kind": "report",
            "entries": entries,
            "at": checked_at,
        }
        updates |= message_updates(me.get("message_count", 0), report)
    return updates


def to_turn(message: dict[str, Any]) -> llm.ChatTurn:
    if message["kind"] == "report":
        titles = "\n".join(f"- {e['story']['title']}" for e in message["entries"])
        return {"role": "assistant", "content": f"I reported these stories:\n{titles}"}
    role = "user" if message["kind"] == "you" else "assistant"
    return {"role": role, "content": message["text"]}


def slack_text(name: str, entries: list[Entry]) -> str:
    def escape(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    lines = [f"*{escape(name)}*"]
    for e in entries:
        link = f"https://news.ycombinator.com/item?id={e['story']['id']}"
        title = escape(e["story"]["title"]).replace("|", "¦")
        lines.append(f"• <{link}|{title}>\n{escape(e['why'])}")
    return "\n".join(lines)
