import os
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

import uvicorn
from dbos import DBOS, DBOSConfig
from fastapi import Depends, FastAPI, HTTPException
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from scout import Scout, ScoutIndex, find_stories_now, register_queues, send

app = FastAPI()

ACTIVE = ["ENQUEUED", "PENDING"]
MESSAGES_SHOWN = 100


def check_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except Exception:
        raise ValueError("Unknown time zone")
    return name


def text(max_length: int) -> Any:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)


class ScheduleInput(BaseModel):
    frequency: Literal["hourly", "daily", "weekdays", "weekly"]
    hour: int = Field(ge=0, le=23)
    timezone: Annotated[str, AfterValidator(check_timezone)]


class NewScout(BaseModel):
    interest: Annotated[str, text(2000)]
    schedule: ScheduleInput


class BriefInput(BaseModel):
    name: Annotated[str, text(80)]
    interest: Annotated[str, text(2000)]
    skip: list[Annotated[str, text(200)]] = Field(max_length=30)
    queries: list[Annotated[str, text(100)]] = Field(min_length=1, max_length=6)


class ScoutEdit(BaseModel):
    brief: BriefInput
    schedule: ScheduleInput


class NewMessage(BaseModel):
    text: Annotated[str, text(4000)]


class ReadUpdate(BaseModel):
    count: int = Field(ge=0)


def now() -> datetime:
    return datetime.now(timezone.utc)


def get_scout(scout_id: str) -> Scout:
    if not ScoutIndex.has(scout_id):
        raise HTTPException(404, "No such scout")
    return Scout.ref(scout_id)


ScoutParam = Annotated[Scout, Depends(get_scout)]


@app.get("/api/scouts")
def list_scouts() -> list[dict[str, Any]]:
    scouts = []
    for scout_id, created_at in ScoutIndex.all().items():
        me = Scout.ref(scout_id).state.get_many(
            ["brief", "message_count", "read_count"]
        )
        scouts.append(
            {
                "id": scout_id,
                "created_at": created_at,
                "name": me["brief"]["name"] if "brief" in me else "New scout",
                "unread": me.get("message_count", 0) - me.get("read_count", 0),
            }
        )
    return sorted(scouts, key=lambda s: s["created_at"])


@app.post("/api/scouts")
def create_scout(body: NewScout) -> dict[str, str]:
    scout = Scout.ref(str(uuid.uuid4()))
    created_at = now()
    send(scout.start, body.interest, body.schedule.model_dump(), created_at)
    # The scout adds itself too. Adding it here lets the app show it right away.
    ScoutIndex.add(scout.object_id, created_at)
    return {"id": scout.object_id}


@app.get("/api/scouts/{scout_id}")
def show_scout(scout: ScoutParam) -> dict[str, Any]:
    me = scout.state.get_many(
        ["brief", "schedule", "last_checked", "message_count", "read_count"]
    )
    count = me.get("message_count", 0)
    # A durable object's methods are workflows, so DBOS already knows what it's doing
    active = DBOS.list_workflows(
        object_name=scout.object_name,
        object_id=scout.object_id,
        status=ACTIVE,
        load_input=False,
        load_output=False,
    )
    checks = DBOS.list_workflows(
        object_name=scout.object_name,
        object_id=scout.object_id,
        name=Scout.find_stories.__qualname__,
        status=["SUCCESS", "ERROR"],
        sort_desc=True,
        limit=1,
        load_input=False,
    )
    schedule = DBOS.get_schedule(scout.schedule_name)
    return {
        "id": scout.object_id,
        "brief": me.get("brief"),
        "schedule": me.get("schedule"),
        "paused": schedule is not None and schedule["status"] == "PAUSED",
        "last_checked": me.get("last_checked"),
        "last_check": (
            {
                "failed": checks[0].status == "ERROR",
                "result": checks[0].output if checks[0].status == "SUCCESS" else None,
            }
            if checks
            else None
        ),
        "active": sorted({w.name.removeprefix("Scout.") for w in active}),
        "messages": scout.messages(count, MESSAGES_SHOWN),
        "message_count": count,
        "read_count": me.get("read_count", 0),
    }


@app.put("/api/scouts/{scout_id}")
def edit_scout(scout: ScoutParam, body: ScoutEdit) -> None:
    # Wait for the edit, so the app's next read shows it
    send(scout.edit, body.brief.model_dump(), body.schedule.model_dump()).get_result()


@app.delete("/api/scouts/{scout_id}")
def delete_scout(scout: ScoutParam) -> None:
    send(scout.delete)


@app.post("/api/scouts/{scout_id}/messages")
def send_message(scout: ScoutParam, body: NewMessage) -> dict[str, str]:
    return {"id": send(scout.on_message, body.text, now()).workflow_id}


@app.post("/api/scouts/{scout_id}/check")
def check_now(scout: ScoutParam) -> dict[str, str]:
    return {"id": find_stories_now(scout, now()).workflow_id}


@app.post("/api/scouts/{scout_id}/pause")
def pause_scout(scout: ScoutParam) -> None:
    DBOS.pause_schedule(scout.schedule_name)


@app.post("/api/scouts/{scout_id}/resume")
def resume_scout(scout: ScoutParam) -> None:
    DBOS.resume_schedule(scout.schedule_name)


@app.post("/api/scouts/{scout_id}/read")
def mark_read(scout: ScoutParam, body: ReadUpdate) -> None:
    scout.state.set("read_count", body.count)


if __name__ == "__main__":
    config: DBOSConfig = {
        "name": "scouts",
        "system_database_url": os.environ.get("DBOS_SYSTEM_DATABASE_URL"),
        "conductor_key": os.environ.get("DBOS_CONDUCTOR_KEY"),
        "application_version": "0.1.0",
    }
    DBOS(config=config)
    DBOS.launch()
    register_queues()
    uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False)
