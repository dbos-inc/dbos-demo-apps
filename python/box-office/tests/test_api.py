"""The HTTP API, as the frontend uses it."""

from datetime import datetime, timedelta, timezone
from typing import Any

from dbos import DBOS
from fastapi.testclient import TestClient

import crowd
from event import Event
from main import app
from payments import DECLINED_CARD
from tests.conftest import eventually

client = TestClient(app)


def show(event_id: str) -> dict[str, Any]:
    return client.get(f"/api/events/{event_id}").json()


def create_event(**spec: Any) -> dict[str, Any]:
    body = {
        "name": "Test night",
        "venue": "The Hall",
        "starts_at": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
        "row_count": 2,
        "seats_per_row": 5,
        "price_cents": 2500,
        "hold_seconds": 60,
        "per_customer_limit": 4,
        **spec,
    }
    response = client.post("/api/events", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_sale(dbos: None) -> None:
    event = create_event()
    assert event["status"] == "draft"
    assert event["counts"] == {"available": 10, "held": 0, "sold": 0}
    assert [e["id"] for e in client.get("/api/events").json()["events"]] == [
        event["id"]
    ]

    holds = f"/api/events/{event['id']}/holds"
    refused = client.post(holds, json={"customer": "ada", "count": 2})
    assert refused.status_code == 409
    assert refused.json()["detail"]["reason"] == "not_on_sale"

    assert client.post(f"/api/events/{event['id']}/open").json()["status"] == "on_sale"
    hold = client.post(holds, json={"customer": "ada", "seats": ["A-2", "A-1"]})
    assert hold.status_code == 201
    hold = hold.json()
    assert (hold["seats"], hold["status"]) == (["A-1", "A-2"], "held")
    assert [
        h["id"] for h in client.get(holds, params={"customer": "ada"}).json()["holds"]
    ] == [hold["id"]]

    best = client.post(holds, json={"customer": "bob", "count": 2})
    assert best.status_code == 201
    assert best.json()["seats"] == ["A-3", "A-4"]

    detail = client.get(f"/api/events/{event['id']}").json()
    seats = {s["id"]: s for s in detail["seats"]}
    assert (seats["A-1"]["status"], seats["A-1"]["customer"]) == ("held", "ada")
    # Each hold has an expiry waiting to run
    assert {"method": "expire", "status": "DELAYED", "count": 2} in detail["activity"]

    result = client.post(
        f"/api/holds/{hold['id']}/checkout", json={"card": "4242424242424242"}
    )
    assert result.json()["outcome"] == "purchased"
    # The checkout's inputs, which DBOS stores, don't have the card's number in them
    checkout = DBOS.retrieve_workflow(f"checkout-{hold['id']}").get_status()
    assert "4242424242424242" not in str(checkout.input)
    assert result.json()["hold"]["status"] == "purchased"
    assert [t["seat"] for t in result.json()["tickets"]] == ["A-1", "A-2"]
    assert len(client.get("/api/customers/ada/tickets").json()["tickets"]) == 2
    assert len(client.get(f"/api/events/{event['id']}/sales").json()["payments"]) == 1

    declined = client.post(
        f"/api/holds/{best.json()['id']}/checkout", json={"card": DECLINED_CARD}
    )
    assert declined.json()["outcome"] == "declined"

    released = client.post(holds, json={"customer": "cy", "count": 1}).json()
    assert client.delete(f"/api/holds/{released['id']}").json()["status"] == "released"

    assert client.post(f"/api/events/{event['id']}/cancel").status_code == 202
    eventually(
        lambda: client.get("/api/customers/ada/tickets").json()["tickets"][0]["status"]
        == "refunded"
    )
    # Nothing left to run but the expiries of finished holds, which will find nothing to do
    eventually(
        lambda: {a["method"] for a in show(event["id"])["activity"]} == {"expire"}
    )
    assert client.get(f"/api/events/{event['id']}").json()["status"] == "cancelled"


def test_bad_requests(dbos: None) -> None:
    event = create_event()
    holds = f"/api/events/{event['id']}/holds"
    assert client.post(holds, json={"customer": "ada"}).status_code == 422
    # A sale can't close before it opens
    opens = datetime.now(timezone.utc) + timedelta(hours=2)
    closes = opens - timedelta(hours=1)
    times = {"opens_at": opens.isoformat(), "closes_at": closes.isoformat()}
    spec = {k: v for k, v in event.items() if k not in ("id", "status", "counts")}
    refused = client.post("/api/events", json={**spec, **times})
    assert refused.status_code == 422
    assert "must close after" in refused.text
    assert (
        client.post(
            holds, json={"customer": "ada", "count": 1, "seats": ["A-1"]}
        ).status_code
        == 422
    )
    assert client.post(holds, json={"customer": "  ", "count": 1}).status_code == 422
    assert (
        client.post(
            "/api/events/ev-nope/holds", json={"customer": "ada", "count": 1}
        ).status_code
        == 404
    )
    assert client.get("/api/events/ev-nope").status_code == 404
    assert client.get("/api/holds/nope").status_code == 404
    assert (
        client.post("/api/holds/nope/checkout", json={"card": "4242"}).status_code
        == 404
    )


def test_waitlist(dbos: None) -> None:
    event = create_event(row_count=1, seats_per_row=2)
    path = f"/api/events/{event['id']}"
    waiter = {"customer": "bob", "count": 2}
    assert client.post(f"{path}/crowd").status_code == 409
    refused = client.post(f"{path}/waitlist", json=waiter)
    assert refused.status_code == 409
    assert refused.json()["detail"]["reason"] == "not_on_sale"

    client.post(f"{path}/open")
    hold = client.post(f"{path}/holds", json={"customer": "ada", "count": 2}).json()
    assert client.post(f"{path}/waitlist", json=waiter).json() == {"waitlist": [waiter]}
    client.post(f"{path}/waitlist", json={"customer": "cy", "count": 1})
    assert [w["customer"] for w in show(event["id"])["waitlist"]] == ["bob", "cy"]
    left = client.delete(f"{path}/waitlist", params={"customer": "cy"})
    assert left.json() == {"waitlist": [waiter]}

    refused = client.post(f"{path}/holds", json={"customer": "dee", "count": 1})
    assert refused.json()["detail"]["reason"] == "waitlist"
    client.delete(f"/api/holds/{hold['id']}")
    offered = eventually(
        lambda: client.get(f"{path}/holds", params={"customer": "bob"}).json()["holds"]
    )
    assert offered[0]["seats"] == ["A-1", "A-2"]
    eventually(lambda: show(event["id"])["waitlist"] == [])


def test_presale_draw(dbos: None) -> None:
    presale = {"places": 2, "seconds": 60}
    opens_at = datetime.now(timezone.utc) + timedelta(hours=1)
    event = create_event(opens_at=opens_at.isoformat(), presale=presale)
    path = f"/api/events/{event['id']}"
    draw = {
        "status": "open",
        "places": 2,
        "seconds": 60,
        "entrants": [],
        "winners": [],
        "ends_at": None,
    }
    assert show(event["id"])["draw"] == draw
    entered = client.post(f"{path}/draw", json={"customer": " ada "})
    assert entered.json() == {"entered": True}
    assert show(event["id"])["draw"] == {**draw, "entrants": ["ada"]}

    # Before the sale opens, the crowd enters the draw too
    assert client.post(f"{path}/crowd").status_code == 202
    eventually(
        lambda: len(show(event["id"])["draw"]["entrants"]) > crowd.BUYERS_AT_ONCE
    )

    client.post(f"{path}/open")
    draw = show(event["id"])["draw"]
    assert draw["status"] == "presale"
    assert len(draw["winners"]) == 2
    assert draw["ends_at"] is not None
    refused = client.post(f"{path}/holds", json={"customer": "bob", "count": 1})
    assert refused.status_code == 409
    assert refused.json()["detail"]["reason"] == "presale"
    late = client.post(f"{path}/draw", json={"customer": "bob"})
    assert late.status_code == 409
    assert late.json()["detail"]["reason"] == "draw_closed"

    # During the presale, only the winners in the crowd buy
    assert client.post(f"{path}/crowd").status_code == 202
    eventually(lambda: show(event["id"])["counts"]["available"] < 10)
    customers = {s["customer"] for s in show(event["id"])["seats"]} - {None}
    assert customers <= set(draw["winners"])


def test_presale_that_the_crowd_did_not_win(dbos: None) -> None:
    opens_at = datetime.now(timezone.utc) + timedelta(hours=1)
    presale = {"places": 2, "seconds": 60}
    event = create_event(opens_at=opens_at.isoformat(), presale=presale)
    path = f"/api/events/{event['id']}"
    client.post(f"{path}/draw", json={"customer": "ada"})
    client.post(f"{path}/open")
    assert client.post(f"{path}/crowd").status_code == 409


def test_presale_needs_a_later_opening(dbos: None) -> None:
    event = create_event()
    spec = {k: v for k, v in event.items() if k not in ("id", "status", "counts")}
    now = datetime.now(timezone.utc).isoformat()
    for opens_at in (None, now):
        body = {**spec, "opens_at": opens_at, "presale": {"places": 1, "seconds": 60}}
        refused = client.post("/api/events", json=body)
        assert refused.status_code == 422
        assert "opens at a later time" in refused.text


def test_sales_alerts(dbos: None) -> None:
    event = create_event(row_count=1, seats_per_row=2)
    path = f"/api/events/{event['id']}"
    assert show(event["id"])["alerts"] == []
    assert show(event["id"])["draw"] is None
    client.post(f"{path}/open")
    hold = client.post(f"{path}/holds", json={"customer": "ada", "count": 1}).json()
    client.post(f"/api/holds/{hold['id']}/checkout", json={"card": "4242"})
    [alert] = eventually(lambda: show(event["id"])["alerts"])
    assert (alert["percent"], alert["message"]) == (50, "50% sold")
    assert datetime.fromisoformat(alert["sent_at"]).tzinfo is not None


def test_crowd(dbos: None) -> None:
    opens_at = datetime.now(timezone.utc).isoformat()
    event = create_event(row_count=2, seats_per_row=10, opens_at=opens_at)
    for buyer in crowd.send(Event.ref(event["id"]), event["per_customer_limit"]):
        buyer.join()
    assert show(event["id"])["counts"]["available"] == 0
