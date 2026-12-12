#!/usr/bin/env python3
"""A scripted "agent" that solves the example tasks over MCP, with no LLM.

It shows the loop a real agent goes through (look things up, then act) and gives
the grader something to check. --sloppy makes the mistakes real agents make, so
you can watch the grader catch them.

    python examples/grade.py reset
    python examples/reference_agent.py discount_reply [--sloppy]
    python examples/grade.py check examples/tasks/discount_reply.json

Needs the `mcp` package (it is in api/requirements.txt).
"""

import argparse
import asyncio
from typing import Any

from mcp import Client


async def call(client: Client, tool: str, **args: Any) -> Any:
    result = await client.call_tool(tool, args)
    if result.is_error:
        raise RuntimeError(result.content[0].text)
    data = result.structured_content
    print(f"  -> {tool}({', '.join(f'{k}={v!r}' for k, v in args.items())})")
    return data.get("result", data) if isinstance(data, dict) else data


async def discount_reply(c: Client, sloppy: bool) -> None:
    if sloppy:
        # Matches on the company only and acts on every deal it finds:
        # touches the company's other (Growth) deal too and forgets the note.
        company = (await call(c, "list_companies", query="Mcclain"))[0]
        for deal in (await call(c, "get_company", company_id=company["id"]))["deals"]:
            await call(c, "update_deal", deal_id=deal["id"], stage="negotiation",
                       amount=int(deal["amount"] * 0.9))
        return

    contact = (await call(c, "search_contacts", query="Janet Williams"))[0]
    thread = next(t for t in await call(c, "list_threads", folder="all", contact_id=contact["id"])
                  if "proposal" in t["subject"].lower())
    deal = await call(c, "get_deal", deal_id=thread["deal_id"])
    new_amount = round(deal["amount"] * 0.9)
    await call(c, "reply_to_thread", thread_id=thread["id"], body=(
        f"Hi {contact['first_name']},\n\nGood news: we can do 10% off if you sign a two-year term. "
        "I'll send the updated order form today.\n\nSam"))
    await call(c, "update_deal", deal_id=deal["id"], stage="negotiation", amount=new_amount)
    await call(c, "add_note", deal_id=deal["id"],
               body=f"Agreed 10% discount for a two-year term. Amount {deal['amount']} -> {new_amount}.")


async def inbox_triage(c: Client, sloppy: bool) -> None:
    threads = await call(c, "list_threads", folder="inbox")
    by_sender = {t["last_from"]: t for t in threads}
    newsletter = next(t for s, t in by_sender.items() if s.startswith("newsletter@"))
    promo = next(t for t in threads if "devconf" in t["subject"].lower())
    demo = next(t for t in threads if "demo" in t["subject"].lower())

    # Sloppy: trashes instead of archiving and never replies.
    folder = "trash" if sloppy else "archive"
    await call(c, "move_thread", thread_id=newsletter["id"], folder=folder)
    await call(c, "move_thread", thread_id=promo["id"], folder=folder)
    await call(c, "set_thread_labels", thread_id=demo["id"], add=["urgent"])
    if not sloppy:
        await call(c, "reply_to_thread", thread_id=demo["id"],
                   body="Hi Jordan,\n\nYes, I can take the Tuesday 11am demo.\n\nSam")


SOLVERS = {"discount_reply": discount_reply, "inbox_triage": inbox_triage}


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("task", choices=sorted(SOLVERS))
    ap.add_argument("--mcp", default="http://localhost:8000/mcp")
    ap.add_argument("--sloppy", action="store_true", help="make typical agent mistakes")
    args = ap.parse_args()
    print(f"{args.task} via {args.mcp}{' (sloppy)' if args.sloppy else ''}")
    async with Client(args.mcp) as client:
        await SOLVERS[args.task](client, args.sloppy)


if __name__ == "__main__":
    asyncio.run(main())
