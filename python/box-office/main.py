import os
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, AsyncIterator, Optional

import anyio
import uvicorn
from dbos import DBOS, DBOSConfig, WorkflowHandle
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    StringConstraints,
    model_validator,
)

import crowd
import queries
from db import DATABASE_URL
from event import Event, for_hold, in_mailbox, new_event_id, register_queues
from payments import tokenize_card


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Handlers block on workflows (a checkout waits for its card to be charged), so give
    # them more than FastAPI's default 40 threads, or slow checkouts would queue up holds
    anyio.to_thread.current_default_thread_limiter().total_tokens = 200
    yield


app = FastAPI(lifespan=lifespan)


def utc(value: Optional[datetime]) -> Optional[datetime]:
    """Read a time without a zone as UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def text(max_length: int) -> Any:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)


Time = Annotated[datetime, AfterValidator(utc)]


class Presale(BaseModel):
    places: int = Field(ge=1, le=1000)
    seconds: int = Field(ge=10, le=900)


class NewEvent(BaseModel):
    name: Annotated[str, text(80)]
    venue: Annotated[str, text(80)]
    starts_at: Time
    row_count: int = Field(ge=1, le=26)
    seats_per_row: int = Field(ge=1, le=40)
    price_cents: int = Field(ge=0, le=100_000)
    hold_seconds: int = Field(ge=10, le=900)
    per_customer_limit: int = Field(ge=1, le=10)
    opens_at: Optional[Time] = None
    closes_at: Optional[Time] = None
    presale: Optional[Presale] = None

    @model_validator(mode="after")
    def presale_has_time_for_entries(self) -> "NewEvent":
        now = datetime.now(timezone.utc)
        if self.presale and (self.opens_at is None or self.opens_at <= now):
            raise ValueError("A presale draw needs a sale that opens at a later time")
        return self

    @model_validator(mode="after")
    def closes_after_it_opens(self) -> "NewEvent":
        opens_at = self.opens_at or datetime.now(timezone.utc)
        if self.closes_at is not None and self.closes_at <= opens_at:
            raise ValueError("The sale must close after it opens")
        return self


class NewHold(BaseModel):
    customer: Annotated[str, text(40)]
    seats: Optional[list[Annotated[str, text(8)]]] = Field(
        default=None, min_length=1, max_length=10
    )
    count: Optional[int] = Field(default=None, ge=1, le=10)

    @model_validator(mode="after")
    def seats_or_count(self) -> "NewHold":
        if (self.seats is None) == (self.count is None):
            raise ValueError("Give either seats or count")
        if self.seats is not None:
            self.seats = sorted(set(self.seats))
        return self


class NewWaiter(BaseModel):
    customer: Annotated[str, text(40)]
    count: int = Field(ge=1, le=10)


class NewEntrant(BaseModel):
    customer: Annotated[str, text(40)]


class Card(BaseModel):
    card: Annotated[str, text(30)]


def find_event(event_id: str) -> Event:
    if queries.get_event(event_id, with_seats=False) is None:
        raise HTTPException(404, "No such event")
    return Event.ref(event_id)


def find_hold(hold_id: str) -> dict[str, Any]:
    hold = queries.get_hold(hold_id)
    if hold is None:
        raise HTTPException(404, "No such hold")
    return hold


def result_of(handle: WorkflowHandle[Any]) -> Any:
    """Wait for a queued workflow's result.

    handle.get_result() would do, but it checks on the workflow only once a second. Checking
    more often from every waiting request's thread would mean a lot of queries; awaited on
    the event loop instead, all the waiting requests share one query each interval."""

    async def wait() -> Any:
        waiting = await DBOS.retrieve_workflow_async(handle.workflow_id)
        return await waiting.get_result(polling_interval_sec=0.1)

    return anyio.from_thread.run(wait)


def activity(event_id: str) -> list[dict[str, Any]]:
    """The event's workflows that haven't finished. An Event's methods are workflows, so DBOS
    can list everything an event is doing, or waiting to do."""
    counts: Counter[tuple[str, str]] = Counter()
    for w in DBOS.list_workflows(
        object_name="Event",
        object_id=event_id,
        status=["ENQUEUED", "PENDING", "DELAYED"],
        load_input=False,
        load_output=False,
    ):
        counts[(w.name.rsplit(".", 1)[-1], w.status)] += 1
    return [
        {"method": method, "status": status, "count": count}
        for (method, status), count in sorted(counts.items())
    ]


# ---- Events ----


@app.get("/api/events")
def list_events() -> dict[str, Any]:
    return {"events": queries.list_events()}


@app.post("/api/events")
def create_event(body: NewEvent) -> dict[str, Any]:
    event = Event.ref(new_event_id())
    result_of(in_mailbox(event.create, body.model_dump()))
    return queries.get_event(event.object_id, with_seats=False)


@app.get("/api/events/{event_id}")
def show_event(event_id: str) -> dict[str, Any]:
    event = queries.get_event(event_id)
    if event is None:
        raise HTTPException(404, "No such event")
    event["activity"] = activity(event_id)
    # The rest came from the box office's tables; these are kept inside the object
    inside = Event.ref(event_id)
    event["waitlist"] = inside.waitlist()
    event["alerts"] = inside.alerts()
    event["draw"] = inside.draw()
    if event["draw"] is not None:
        event["draw"]["entrants"] = inside.entrants()
    return event


@app.post("/api/events/{event_id}/open")
def open_sale(event_id: str) -> dict[str, Any]:
    result_of(in_mailbox(find_event(event_id).open_sale))
    return queries.get_event(event_id, with_seats=False)


@app.post("/api/events/{event_id}/close")
def close_sale(event_id: str) -> dict[str, Any]:
    result_of(in_mailbox(find_event(event_id).close_sale))
    return queries.get_event(event_id, with_seats=False)


@app.post("/api/events/{event_id}/cancel", status_code=202)
def cancel_event(event_id: str) -> dict[str, str]:
    # Refunds take a while; the event's activity shows them
    in_mailbox(find_event(event_id).cancel)
    return {"status": "cancelling"}


@app.get("/api/events/{event_id}/sales")
def sales(event_id: str) -> dict[str, Any]:
    find_event(event_id)
    return {"payments": queries.event_sales(event_id)}


@app.post("/api/events/{event_id}/crowd", status_code=202)
def send_crowd(event_id: str) -> dict[str, str]:
    event = find_event(event_id)
    summary = queries.get_event(event_id, with_seats=False)
    draw = event.draw()
    draw_is_open = draw is not None and draw["status"] == "open"
    if summary is None or (summary["status"] != "on_sale" and not draw_is_open):
        raise HTTPException(409, "Tickets for this event aren't on sale.")
    if not crowd.send(event, summary["per_customer_limit"]):
        raise HTTPException(409, "Nobody in the crowd won the presale draw.")
    return {"status": "coming"}


# ---- The presale draw ----


@app.post("/api/events/{event_id}/draw")
def enter_draw(event_id: str, body: NewEntrant) -> dict[str, Any]:
    # Waits in the mailbox, so an entry can't slip in while the winners are being picked
    result = result_of(in_mailbox(find_event(event_id).enter_draw, body.customer))
    if "refused" in result:
        raise HTTPException(409, result["refused"])
    return result


# ---- The waitlist ----


@app.post("/api/events/{event_id}/waitlist")
def join_waitlist(event_id: str, body: NewWaiter) -> dict[str, Any]:
    event = find_event(event_id)
    result = result_of(in_mailbox(event.join_waitlist, body.customer, body.count))
    if "refused" in result:
        raise HTTPException(409, result["refused"])
    return result


@app.delete("/api/events/{event_id}/waitlist")
def leave_waitlist(event_id: str, customer: str) -> dict[str, Any]:
    event = find_event(event_id)
    result_of(in_mailbox(event.leave_waitlist, customer))
    return {"waitlist": event.waitlist()}


# ---- Holds and checkout ----


@app.post("/api/events/{event_id}/holds", status_code=201)
def hold_seats(event_id: str, body: NewHold) -> dict[str, Any]:
    event = find_event(event_id)
    # Called directly, so it runs right away, alongside every other buyer's hold
    result = event.hold(body.customer, body.seats, body.count)
    if "refused" in result:
        raise HTTPException(409, result["refused"])
    return result["hold"]


@app.get("/api/events/{event_id}/holds")
def customer_holds(event_id: str, customer: str) -> dict[str, Any]:
    return {"holds": queries.open_holds(event_id, customer)}


@app.get("/api/holds/{hold_id}")
def show_hold(hold_id: str) -> dict[str, Any]:
    return find_hold(hold_id)


@app.delete("/api/holds/{hold_id}")
def release_hold(hold_id: str) -> dict[str, Any]:
    event = Event.ref(find_hold(hold_id)["event_id"])
    result_of(for_hold(event.release, hold_id, f"give-back-{hold_id}"))
    return find_hold(hold_id)


@app.post("/api/holds/{hold_id}/checkout")
def checkout(hold_id: str, body: Card) -> dict[str, Any]:
    event = Event.ref(find_hold(hold_id)["event_id"])
    # One checkout per hold: a second request for the same hold gets the first one's outcome
    outcome = result_of(
        for_hold(
            event.checkout, hold_id, f"checkout-{hold_id}", tokenize_card(body.card)
        )
    )
    return {
        "outcome": outcome,
        "hold": find_hold(hold_id),
        "tickets": queries.hold_tickets(hold_id),
    }


# ---- Customers ----


@app.get("/api/customers/{customer}/tickets")
def customer_tickets(customer: str) -> dict[str, Any]:
    return {"tickets": queries.customer_tickets(customer)}


# ---- For demonstration purposes only ----


@app.post("/api/crash")
def crash() -> None:
    """Crash the app. When it starts again, DBOS recovers the workflows that were running."""
    os._exit(1)


# ---- The frontend, once it's built ----

FRONTEND = Path(__file__).parent / "frontend" / "dist"
if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True))


def launch() -> None:
    config: DBOSConfig = {
        "name": "box-office",
        # Same database as the box office's tables, so their transactions can enqueue workflows
        "system_database_url": DATABASE_URL,
        "conductor_key": os.environ.get("DBOS_CONDUCTOR_KEY"),
        "application_version": "0.1.0",
        "sys_db_pool_size": 30,
    }
    DBOS(config=config)
    DBOS.launch()
    register_queues()


if __name__ == "__main__":
    launch()
    if not FRONTEND.is_dir():
        print("The frontend isn't built, so there's only the API. See README.md.")
    uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False)
