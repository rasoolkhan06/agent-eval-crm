"""Public-demo mode (DEMO_MODE=1): guardrails for one shared, login-free world,
plus the single-image bits (UI served by the API, Render's hostname allowed for MCP)."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from mcp import Client

from app import demo
from app.main import create_app
from app.mcp_server import build_mcp


@pytest.fixture
def demo_client(monkeypatch, client):  # `client` first: it creates and seeds the DB
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setenv("DEMO_MAX_WRITES", "3")
    monkeypatch.setenv("DEMO_MAX_SNAPSHOTS", "2")  # the baseline counts
    monkeypatch.setenv("DEMO_MAX_BODY_BYTES", "2000")
    demo.reset_world()
    with TestClient(create_app()) as c:
        yield c
    demo.reset_world()


def _note(c, text="hi", **kw):
    return c.post("/api/notes", json={"body": text, "deal_id": 1}, **kw)


def test_demo_is_off_by_default(client):
    assert client.get("/api/sandbox/state").json()["demo"] is None
    assert client.post("/api/sandbox/snapshots", json={"name": "baseline"}).status_code == 201


def test_state_reports_the_timed_reset(demo_client):
    info = demo_client.get("/api/sandbox/state").json()["demo"]
    assert info["reset_minutes"] == 60 and info["max_writes"] == 3
    assert info["next_reset_at"]


def test_baseline_is_read_only(demo_client):
    r = demo_client.post("/api/sandbox/snapshots", json={"name": "baseline"})
    assert r.status_code == 422 and "read-only" in r.json()["detail"]


def test_snapshot_cap_allows_overwrites(demo_client):
    assert demo_client.post("/api/sandbox/snapshots", json={"name": "mine"}).status_code == 201
    r = demo_client.post("/api/sandbox/snapshots", json={"name": "another"})
    assert r.status_code == 422 and "2 snapshots" in r.json()["detail"]
    assert demo_client.post("/api/sandbox/snapshots", json={"name": "mine"}).status_code == 201


def test_write_cap_rolls_back_and_reset_clears_it(demo_client):
    for _ in range(3):
        assert _note(demo_client).status_code == 201
    r = _note(demo_client, "one too many")
    assert r.status_code == 422 and "demo limit" in r.json()["detail"]
    notes = demo_client.get("/api/sandbox/diff").json()["summary"]["notes"]
    assert notes["added"] == 3  # the rejected write left nothing behind

    demo_client.post("/api/sandbox/reset")
    assert _note(demo_client).status_code == 201


def test_write_cap_reaches_agents_over_mcp(demo_client):
    for _ in range(3):
        _note(demo_client)

    async def go():
        async with Client(build_mcp()) as c:
            return await c.call_tool("add_note", {"body": "x", "deal_id": 1})

    r = asyncio.run(go())
    assert r.is_error and "demo limit" in r.content[0].text


def test_body_limit(demo_client):
    assert _note(demo_client, "x" * 3000).status_code == 413

    def chunks(text):  # no Content-Length: sent chunked
        body = f'{{"body": "{text}", "deal_id": 1}}'.encode()
        yield from (body[i:i + 500] for i in range(0, len(body), 500))

    headers = {"content-type": "application/json"}
    assert demo_client.post("/api/notes", content=chunks("y" * 3000), headers=headers).status_code == 413
    assert demo_client.post("/api/notes", content=chunks("small"), headers=headers).status_code == 201


def test_timed_reset_restores_world_and_drops_snapshots(demo_client):
    _note(demo_client)
    demo_client.post("/api/sandbox/snapshots", json={"name": "mine"})
    demo.reset_world()
    state = demo_client.get("/api/sandbox/state").json()
    assert [s["name"] for s in state["snapshots"]] == ["baseline"]
    assert state["audit_entries"] == 0
    assert all(not any(p.values()) for p in demo_client.get("/api/sandbox/diff").json()["summary"].values())


def test_serves_built_ui_next_to_api_and_mcp(monkeypatch, tmp_path, client):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Agent Eval CRM</title>")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    monkeypatch.setenv("STATIC_DIR", str(tmp_path))
    with TestClient(create_app()) as c:
        assert "Agent Eval CRM" in c.get("/").text
        assert c.get("/assets/app.js").text == "console.log(1)"
        assert c.get("/api/health").json()["ok"] is True
        assert c.post("/mcp", json={}).status_code != 404  # still routed to MCP


def _initialize(c, host):
    return c.post("/mcp", headers={"Host": host, "Accept": "application/json, text/event-stream"},
                  json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                   "clientInfo": {"name": "test", "version": "0"}}})


def test_render_hostname_is_allowed_for_mcp(monkeypatch, client):
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", "agent-eval-crm.onrender.com")
    with TestClient(create_app()) as c:
        assert _initialize(c, "agent-eval-crm.onrender.com").status_code == 200
        assert _initialize(c, "evil.example").status_code in (403, 421)
