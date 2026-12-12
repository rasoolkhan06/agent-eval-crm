from types import SimpleNamespace

from sqlalchemy.exc import OperationalError

from app.db import get_db


def test_health_and_state(client):
    assert client.get("/api/health").json() == {"ok": True, "database": "ok"}
    state = client.get("/api/sandbox/state").json()
    assert state["counts"]["deals"] == 24
    assert [s["name"] for s in state["snapshots"]] == ["baseline"]
    assert state["audit_entries"] == 0


def test_update_deal_shows_in_diff(client):
    deal = client.get("/api/deals", params={"stage": "proposal"}).json()[0]
    r = client.patch(f"/api/deals/{deal['id']}", json={"stage": "negotiation"})
    assert r.status_code == 200 and r.json()["stage"] == "negotiation"

    diff = client.get("/api/sandbox/diff").json()
    assert diff["summary"] == {"deals": {"added": 0, "removed": 0, "changed": 1}}
    change = diff["diff"]["deals"]["changed"][0]
    assert change == {"id": deal["id"], "fields": {"stage": {"before": "proposal", "after": "negotiation"}}}

    # with nothing ignored, the bumped updated_at shows up too
    full = client.get("/api/sandbox/diff", params={"ignore": ""}).json()
    assert set(full["diff"]["deals"]["changed"][0]["fields"]) == {"stage", "updated_at"}


def test_reset_restores_baseline_and_ids(client):
    contact = client.post("/api/contacts", json={"first_name": "Ada", "last_name": "Lovelace",
                                                 "email": "ada@example.test"}).json()
    client.post("/api/threads/1/move", json={"folder": "archive"})
    assert client.get("/api/sandbox/diff").json()["summary"]

    r = client.post("/api/sandbox/reset", params={"snapshot": "baseline"})
    assert r.status_code == 200
    assert client.get("/api/sandbox/diff").json()["diff"] == {}
    assert client.get("/api/sandbox/audit").json() == []

    # ids are reproducible after a reset: the same create gets the same id
    again = client.post("/api/contacts", json={"first_name": "Ada", "last_name": "Lovelace",
                                               "email": "ada@example.test"}).json()
    assert again["id"] == contact["id"]


def test_named_snapshot(client):
    client.patch("/api/deals/1", json={"amount": 1})
    assert client.post("/api/sandbox/snapshots", json={"name": "after-step-1"}).status_code == 201
    client.patch("/api/deals/2", json={"amount": 2})
    diff = client.get("/api/sandbox/diff", params={"against": "after-step-1"}).json()
    assert [c["id"] for c in diff["diff"]["deals"]["changed"]] == [2]
    assert client.post("/api/sandbox/snapshots", json={"name": "bad name!"}).status_code == 422


def test_errors_map_to_404_and_422(client):
    assert client.get("/api/deals/999").status_code == 404
    assert client.get("/api/threads/999").status_code == 404
    assert client.post("/api/sandbox/reset", params={"snapshot": "nope"}).status_code == 404
    assert client.patch("/api/deals/1", json={"stage": "bogus"}).status_code == 422
    assert client.patch("/api/deals/1", json={"amount": -5}).status_code == 422
    assert client.post("/api/notes", json={"body": "orphan"}).status_code == 422
    assert client.post("/api/threads/1/move", json={"folder": "spam"}).status_code == 422
    dup = client.get("/api/contacts").json()[0]["email"]
    r = client.post("/api/contacts", json={"first_name": "A", "last_name": "B", "email": dup})
    assert r.status_code == 422 and "already exists" in r.json()["detail"]
    # failed writes leave no trace
    assert client.get("/api/sandbox/diff").json()["diff"] == {}


def test_reply_goes_to_customer_and_appears_in_sent(client):
    thread = client.get("/api/threads", params={"q": "discount"}).json()[0]
    customer = thread["last_from"]
    r = client.post(f"/api/threads/{thread['id']}/reply", json={"body": "We can do 10% on two years."})
    assert r.status_code == 201
    last = r.json()["emails"][-1]
    assert last["direction"] == "outbound" and last["to_addrs"] == [customer]
    sent_ids = [t["id"] for t in client.get("/api/threads", params={"folder": "sent"}).json()]
    assert thread["id"] in sent_ids


def test_read_labels_and_folders(client):
    unread = client.get("/api/threads", params={"unread_only": True}).json()
    tid = unread[0]["id"]
    client.post(f"/api/threads/{tid}/read", json={"read": True})
    assert tid not in [t["id"] for t in client.get("/api/threads", params={"unread_only": True}).json()]

    client.post(f"/api/threads/{tid}/labels", json={"add": ["urgent"]})
    assert [t["id"] for t in client.get("/api/threads", params={"label": "urgent"}).json()] == [tid]

    client.post(f"/api/threads/{tid}/move", json={"folder": "archive"})
    assert tid not in [t["id"] for t in client.get("/api/threads").json()]
    assert tid in [t["id"] for t in client.get("/api/threads", params={"folder": "archive"}).json()]


def test_audit_records_source(client):
    client.post("/api/notes", json={"body": "hello", "deal_id": 1})
    audit = client.get("/api/sandbox/audit").json()
    assert [(a["source"], a["action"]) for a in audit] == [("rest", "add_note")]


def test_health_fails_when_the_database_does(client):
    class DeadSession:
        def get_bind(self):
            return SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

        def execute(self, *_):
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    client.app.dependency_overrides[get_db] = lambda: DeadSession()
    try:
        r = client.get("/api/health")
    finally:
        client.app.dependency_overrides.clear()
    assert r.status_code == 503
    assert r.json() == {"ok": False, "database": "OperationalError"}
