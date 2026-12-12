"""End-to-end: the reference agent solves each example task over MCP, the grader
checks the diff. Careful runs must pass every check; sloppy runs must fail
exactly the checks their mistakes break."""

import asyncio
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from mcp import Client

from app.mcp_server import build_mcp

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, EXAMPLES / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # @dataclass resolves annotations through sys.modules
    spec.loader.exec_module(module)
    return module


grade = _load("grade")
agent = _load("reference_agent")


def _run(client, task_id: str, sloppy: bool) -> dict[str, bool]:
    async def go():
        async with Client(build_mcp()) as c:
            await agent.SOLVERS[task_id](c, sloppy)

    asyncio.run(go())
    task = json.loads((EXAMPLES / "tasks" / f"{task_id}.json").read_text())
    diff = client.get("/api/sandbox/diff", params={"against": task["against"]}).json()["diff"]
    return {r.name: r.passed for r in grade.grade(task, diff)}


@pytest.mark.parametrize("task_id", ["discount_reply", "inbox_triage"])
def test_careful_agent_passes(client, task_id):
    results = _run(client, task_id, sloppy=False)
    assert all(results.values()), results


def test_sloppy_discount_is_caught(client):
    failed = {name for name, ok in _run(client, "discount_reply", sloppy=True).items() if not ok}
    assert failed == {
        "replied in Janet's thread",
        "note on the deal mentions the discount",
        "other deals untouched (incl. the same company's Growth deal)",
    }


def test_sloppy_triage_is_caught(client):
    failed = {name for name, ok in _run(client, "inbox_triage", sloppy=True).items() if not ok}
    assert failed == {"newsletter archived", "DevConf promo archived", "replied to Jordan", "nothing moved to trash"}


def test_doing_nothing_fails_every_positive_check(client):
    task = json.loads((EXAMPLES / "tasks" / "discount_reply.json").read_text())
    results = grade.grade(task, {})
    assert [r.passed for r in results] == [False, False, False, False, True, True, True, True]
