from fastapi.testclient import TestClient

from main import app
from tests.test_scout import DAILY, HOURLY, eventually, world  # noqa: F401

client = TestClient(app)


def show(scout_id):
    return client.get(f"/api/scouts/{scout_id}").json()


def test_a_scouts_life(world):  # noqa: F811
    assert client.get("/api/scouts").json() == []
    body = {"interest": "postgres", "schedule": DAILY}
    scout_id = client.post("/api/scouts", json=body).json()["id"]
    # It's listed right away
    assert [s["id"] for s in client.get("/api/scouts").json()] == [scout_id]
    eventually(lambda: show(scout_id)["message_count"] == 1)
    eventually(lambda: show(scout_id)["active"] == [])

    scout = show(scout_id)
    assert scout["brief"]["name"] == "Postgres"
    assert scout["last_check"] == {
        "failed": False,
        "result": {"looked_at": 2, "sent": 2},
    }
    assert [e["story"]["id"] for e in scout["messages"][0]["entries"]] == ["1", "2"]

    assert client.get("/api/scouts").json()[0]["unread"] == 1
    client.post(f"/api/scouts/{scout_id}/read", json={"count": 1})
    assert client.get("/api/scouts").json()[0]["unread"] == 0

    message = client.post(f"/api/scouts/{scout_id}/messages", json={"text": " hello "})
    eventually(lambda: show(scout_id)["message_count"] == 3)
    question, answer = show(scout_id)["messages"][1:]
    assert (question["id"], question["text"]) == (message.json()["id"], "hello")
    assert answer["text"] == "re: hello"

    client.post(f"/api/scouts/{scout_id}/pause")
    assert show(scout_id)["paused"]
    edit = {"brief": {**scout["brief"], "name": "PG"}, "schedule": HOURLY}
    assert client.put(f"/api/scouts/{scout_id}", json=edit).status_code == 200
    scout = show(scout_id)
    assert (scout["brief"]["name"], scout["schedule"]) == ("PG", HOURLY)
    assert scout["paused"]
    client.post(f"/api/scouts/{scout_id}/resume")
    assert not show(scout_id)["paused"]

    client.delete(f"/api/scouts/{scout_id}")
    eventually(lambda: client.get("/api/scouts").json() == [])
    assert client.get(f"/api/scouts/{scout_id}").status_code == 404


def test_bad_requests_are_refused(world):  # noqa: F811
    def create(interest="postgres", **schedule):
        body = {"interest": interest, "schedule": {**DAILY, **schedule}}
        return client.post("/api/scouts", json=body).status_code

    assert create(interest="   ") == 422
    assert create(frequency="constantly") == 422
    assert create(hour=24) == 422
    assert create(timezone="Mars/Olympus_Mons") == 422
    assert create(timezone="../../etc/passwd") == 422
    assert client.post("/api/scouts/nobody/check").status_code == 404
