import asyncio

from mcp import Client

from app.mcp_server import build_mcp


def _run(coro):
    return asyncio.run(coro)


def test_mcp_lists_tools_with_docs():
    async def go():
        async with Client(build_mcp()) as c:
            return (await c.list_tools()).tools

    tools = {t.name: t for t in _run(go())}
    for name in ("search_contacts", "get_deal", "update_deal", "add_note", "list_threads",
                 "reply_to_thread", "move_thread", "set_thread_labels"):
        assert name in tools and tools[name].description
    # sandbox controls are not reachable by the agent
    assert not any("reset" in n or "snapshot" in n or "diff" in n for n in tools)
    # stage is an enum in the schema, so agents see the valid values
    stage = tools["update_deal"].input_schema["properties"]["stage"]
    assert "negotiation" in str(stage)


def test_mcp_round_trip_is_audited_and_diffed(client):
    async def go():
        async with Client(build_mcp()) as c:
            threads = await c.call_tool("list_threads", {"query": "discount", "limit": 1})
            deal_id = threads.structured_content["result"][0]["deal_id"]
            r = await c.call_tool("update_deal", {"deal_id": deal_id, "stage": "negotiation"})
            assert not r.is_error
            return deal_id

    deal_id = _run(go())
    diff = client.get("/api/sandbox/diff").json()["diff"]
    assert diff["deals"]["changed"] == [
        {"id": deal_id, "fields": {"stage": {"before": "proposal", "after": "negotiation"}}}
    ]
    audit = client.get("/api/sandbox/audit", params={"source": "mcp"}).json()
    assert [a["action"] for a in audit] == ["update_deal"]


def test_mcp_errors_are_readable():
    async def go():
        async with Client(build_mcp()) as c:
            missing = await c.call_tool("get_deal", {"deal_id": 999})
            orphan = await c.call_tool("add_note", {"body": "x"})
            return missing, orphan

    missing, orphan = _run(go())
    assert missing.is_error and "deal 999 not found" in missing.content[0].text
    assert orphan.is_error and "needs a deal_id or a contact_id" in orphan.content[0].text
