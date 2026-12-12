# Agent Eval CRM

A small CRM and email inbox for AI agents to work in, with **snapshot, reset and diff** so you can grade exactly what an agent changed.

**Agent environment / RL sandbox: FastAPI + Postgres + MCP**

**Live demo: [agent-eval-crm.onrender.com](https://agent-eval-crm.onrender.com)**. It runs on Render's free plan, so the first visit after 15 idle minutes takes about a minute to wake. Every visitor shares one world, which resets to the baseline every hour.

![Sandbox view after an agent finished two tasks over MCP: a row-level diff against the baseline, and an audit log of every write tagged by source](docs/screenshots/sandbox.png)

Testing agents against real SaaS is slow, flaky and unsafe, and it gives you no ground truth. Agent Eval CRM is a self-contained business app with a deterministic world. Agents act through MCP. People watch and poke through a web UI. A grader resets the world, lets the agent run, then asks the sandbox for a row-level diff of everything that changed.

- **Realistic, linked data.** Companies, contacts, deals, notes, tasks and email threads point at each other, so a task like "reply to the discount request and move that deal to negotiation" spans the inbox and the CRM.
- **One correct answer.** The seed is deterministic (same ids and same text on every run) and has deliberate decoys, such as a second deal at the same company.
- **Same rules everywhere.** MCP tools, REST endpoints and the UI all go through one service layer, with the same validation and errors.
- **Grading built in.** Named snapshots, one-call reset, a row-level diff with before and after values, and an audit log that records whether each write came from MCP or REST.
- **Watch it live.** The UI polls the diff and marks every row the agent touched while it works.

<p>
  <img src="docs/screenshots/inbox.png" width="49%" alt="Inbox: the threads the agent replied to or labelled are marked in orange, with the agent's reply at the bottom of the open thread">
  <img src="docs/screenshots/deals.png" width="49%" alt="Deals board: the deal the agent moved to negotiation and discounted to $81,000 is highlighted">
</p>

## Architecture

```mermaid
flowchart LR
    agent["AI agent<br/>(any MCP client)"]
    grader["Grader<br/>examples/grade.py"]
    browser["Web UI<br/>React + Vite"]

    subgraph stack["docker compose"]
        nginx["nginx<br/>static UI + proxy"]
        subgraph api["FastAPI app"]
            mcp["/mcp<br/>MCP tools"]
            rest["/api<br/>REST"]
            sandbox["/api/sandbox<br/>snapshot · reset · diff · audit"]
            services["services.py<br/>validation + audit log"]
            snap["snapshot.py<br/>dump · restore · diff"]
        end
        db[("Postgres 16")]
    end

    agent -- "streamable HTTP" --> mcp
    browser --> nginx
    nginx -- "/api, /mcp" --> rest
    grader -- "reset, diff" --> sandbox
    mcp --> services
    rest --> services
    sandbox --> snap
    services --> db
    snap --> db
```

- **`services.py`** holds every read and write. Each write lands in the audit log tagged `mcp` or `rest`.
- **`snapshot.py`** dumps the world tables to JSON, restores them (realigning Postgres id sequences, so ids stay reproducible after a reset), and diffs two worlds by table and row id.
- **Sandbox controls are REST-only on purpose.** The agent under test can't reset the world or read its own grading.
- **Reading has no side effects.** Opening a thread in the UI or calling `get_thread` doesn't mark it read, so browsing never shows up in the diff.
- **Display currency is UI-only.** A header menu shows amounts in USD, EUR, GBP or INR at fixed rates. Data, the API, MCP tools and the diff stay in USD, so graders always compare stored values.

## Quickstart

### Docker

```bash
docker compose up --build
```

| What | URL |
|---|---|
| Web UI | http://localhost:8080 |
| REST API and docs | http://localhost:8000/docs |
| MCP endpoint | http://localhost:8000/mcp (or http://localhost:8080/mcp through nginx) |

The API seeds the database and saves a `baseline` snapshot the first time it starts.

### Local development (no Docker)

Requires Python 3.11+ (developed on 3.14) and Node 22. Uses SQLite. Run from the repo root:

```bash
# API on :8000
cd api
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload

# Web UI on :5173 (proxies /api and /mcp to :8000), in a second terminal
cd web
npm install && npm run dev
```

### Hosted demo (Render)

The root [`Dockerfile`](Dockerfile) builds one image with the UI, REST API and MCP endpoint on a single port, using SQLite inside the container. [`render.yaml`](render.yaml) deploys it as a free Render web service:

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/rasoolkhan06/agent-eval-crm)

On the free plan the service sleeps after 15 minutes without traffic and takes about a minute to wake. Its disk is wiped on every restart, so each wake starts from a freshly seeded world.

A hosted demo is one shared world with no login, so `DEMO_MODE=1` adds guardrails:

| Setting | Default | Effect |
|---|---|---|
| `DEMO_RESET_MINUTES` | 60 | resets to the baseline on a timer and drops extra snapshots |
| `DEMO_MAX_WRITES` | 1000 | writes allowed between resets. Past that, writes return 422 until someone resets |
| `DEMO_MAX_SNAPSHOTS` | 20 | snapshots kept, baseline included. The baseline itself is read-only |
| `DEMO_MAX_BODY_BYTES` | 65536 | larger request bodies get 413 |

MCP accepts Render's public hostname automatically (`RENDER_EXTERNAL_HOSTNAME`). For a custom domain, add it to `MCP_ALLOWED_HOSTS`. Because visitors share the world, grade agents on a local copy.

The same image runs locally, with everything on http://localhost:8000:

```bash
docker build -t agent-eval-crm . && docker run -p 8000:8000 -e DEMO_MODE=1 agent-eval-crm
```

## Connect an agent

Any MCP client that speaks streamable HTTP works. With Claude Code:

```bash
claude mcp add --transport http agent-eval http://localhost:8000/mcp
```

To try the hosted demo instead, use `https://agent-eval-crm.onrender.com/mcp`.

From Python, with the official SDK:

```python
import asyncio
from mcp import Client

async def main():
    async with Client("http://localhost:8000/mcp") as client:
        result = await client.call_tool("list_deals", {"stage": "proposal"})
        print(result.structured_content)

asyncio.run(main())
```

The server's instructions tell the agent who it is: Sam Rivera, an account executive at Northpeak, a fictional analytics vendor. Every address in the world uses the reserved `.test` domain.

## Grade a run

```bash
python examples/grade.py reset                                      # back to baseline
python examples/grade.py prompt examples/tasks/discount_reply.json  # the instruction for the agent
# ... the agent works over MCP ...
python examples/grade.py check examples/tasks/discount_reply.json   # exit 0 only if every check passes
```

`grade.py` uses only the standard library. Add `--json` after `check` for machine-readable output, or `--api URL` before the command to point at another sandbox.

Here is a careless agent caught by the grader. It acted on every deal at the company, never replied and added no note:

```text
task: discount_reply
  PASS  deal moved to negotiation: 'proposal' -> 'negotiation'
  PASS  amount lowered by 10%: 90000 -> 81000
  FAIL  replied in Janet's thread: found 0 matching added emails row(s), need 1
  FAIL  note on the deal mentions the discount: found 0 matching added notes row(s), need 1
  FAIL  other deals untouched (incl. the same company's Growth deal): unexpected changes to deals ids [15]
  PASS  no new threads: no unexpected changes
  PASS  contacts untouched: no unexpected changes
  PASS  companies untouched: no unexpected changes
score: 5/8  (failed)
```

To reproduce this without an LLM, run the scripted reference agent: `api/.venv/bin/python examples/reference_agent.py discount_reply --sloppy`. It needs the `mcp` package, hence the API's virtualenv. Drop `--sloppy` for a run that scores 8/8.

### Test with a real agent

Run the agent from an empty folder, so it can't read the task files (they hold the answers). Give it only the MCP tools, so it can't call the reset or diff endpoints itself:

```bash
python examples/grade.py reset
mkdir -p /tmp/agent-test && cd /tmp/agent-test
echo '{"mcpServers":{"agent-eval":{"type":"http","url":"http://localhost:8000/mcp"}}}' > mcp.json

claude -p "$(python ~/agent-eval-crm/examples/grade.py prompt ~/agent-eval-crm/examples/tasks/discount_reply.json)" \
  --mcp-config mcp.json --strict-mcp-config \
  --allowedTools "mcp__agent-eval" --disallowedTools "Bash" "Read" "Write" "Edit"

cd ~/agent-eval-crm && python examples/grade.py check examples/tasks/discount_reply.json
```

Claude Code, run this way on 2026-12-12, scored **8/8 on both example tasks**. It scored 8/8 on both again on 2026-12-13 against the hosted demo, with the MCP URL set to `https://agent-eval-crm.onrender.com/mcp`. On `discount_reply` it made four writes (the reply, the deal update, the note and the thread timestamp) and left the decoy deal alone. On `inbox_triage` it archived the two noise threads, labelled and answered Jordan's request, and deleted nothing.

### Writing a task

A task is a JSON file with a prompt and a list of checks against the diff from a snapshot:

```json
{
  "id": "discount_reply",
  "prompt": "Janet Williams at Mcclain, Miller and Henderson emailed asking for a discount ...",
  "against": "baseline",
  "checks": [
    {"name": "deal moved to negotiation", "type": "changed", "table": "deals", "id": 3,
     "field": "stage", "from": "proposal", "to": "negotiation"},
    {"name": "replied in Janet's thread", "type": "added", "table": "emails",
     "where": {"thread_id": 3, "direction": "outbound"}, "contains": {"body": "10%"}},
    {"name": "other deals untouched", "type": "unchanged", "table": "deals", "except": [3]}
  ]
}
```

| Check | Passes when |
|---|---|
| `changed` | a row's field changed, optionally `from` and/or `to` given values, or to a list that `includes` an item |
| `added` | at least `min` (default 1) added rows match `where` exactly and `contains` a substring (case-insensitive) |
| `unchanged` | a table has no added, removed or changed rows, apart from ids listed in `except` |
| `forbid` | no row had `field` set to the value in `to` (e.g. nothing moved to trash) |

Ids are stable because the seed is deterministic. Two example tasks are in `examples/tasks/`.

## The world

Seeded with Faker seed 42 and a base time of 2026-11-02. Timestamps are stored in UTC and shown in the viewer's local time. Set `SANDBOX_FROZEN_TIME` (read as UTC) to freeze the timestamps of new rows too.

| Table | Rows | Notes |
|---|---|---|
| companies | 12 | each has at least two contacts and two deals, in different stages |
| contacts | 40 | |
| deals | 24 | every stage (lead, qualified, proposal, negotiation, won, lost) appears, with a mix of owners |
| notes, tasks | 12, 16 | linked to deals and contacts |
| threads, emails | 30, 38 | one thread per deal, with wording driven by its stage (e.g. proposal threads ask for a discount), plus 6 noise threads |

## MCP tools

| Area | Tools |
|---|---|
| Companies | `list_companies`, `get_company` |
| Contacts | `search_contacts`, `get_contact`, `create_contact`, `update_contact` |
| Deals | `list_deals`, `get_deal`, `create_deal`, `update_deal` |
| Notes and tasks | `add_note`, `list_tasks`, `create_task`, `complete_task` |
| Inbox | `list_threads`, `get_thread`, `send_email`, `reply_to_thread`, `mark_thread_read`, `move_thread`, `set_thread_labels` |

Each tool has a description written for agents and returns structured content. Stages and folders are enums in the input schema. Errors come back as readable messages (`deal 999 not found`, `stage must be one of [...]`), so the agent can recover.

## REST API

Full interactive docs are at `/docs`.

| Endpoint | Purpose |
|---|---|
| `GET /api/companies`, `GET /api/companies/{id}` | list (`?q=`) and detail |
| `GET /api/contacts`, `POST /api/contacts`, `GET`/`PATCH /api/contacts/{id}` | search (`?q=`, `?company_id=`), create, detail, update |
| `GET /api/deals`, `POST /api/deals`, `GET`/`PATCH /api/deals/{id}` | filter (`?stage=`, `?owner=`), create, detail, update |
| `POST /api/notes`, `GET`/`POST /api/tasks`, `POST /api/tasks/{id}/complete` | notes and tasks |
| `GET /api/threads`, `GET /api/threads/{id}` | `?folder=inbox\|sent\|archive\|trash\|all`, `?q=`, `?unread_only=`, `?label=` |
| `POST /api/emails`, `POST /api/threads/{id}/reply` | send a new email, reply in a thread |
| `POST /api/threads/{id}/read`, `/move`, `/labels` | mark read, move between folders, add or remove labels |

Missing records return 404, and invalid input returns 422 with a `detail` message. `GET /api/health` runs a database query and returns 503 if the database is down.

### Sandbox endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/sandbox/state` | row counts, snapshots, audit log size, and the demo settings when `DEMO_MODE` is on |
| `GET /api/sandbox/snapshots`, `POST /api/sandbox/snapshots {"name"}` | list snapshots, save the current world under a name |
| `POST /api/sandbox/reset?snapshot=baseline` | restore a snapshot and clear the audit log |
| `GET /api/sandbox/diff?against=baseline&ignore=updated_at` | added, removed and changed rows per table, with a summary. Pass `ignore=` to compare every field |
| `GET /api/sandbox/audit?source=mcp` | every write, newest first, with before and after values |

## Tests

```bash
cd api && .venv/bin/pytest
```

The suite covers:
- seed determinism and coverage
- diff, named snapshots, and reset (including reproducible ids)
- 404 and 422 handling
- the inbox actions
- MCP tool schemas and errors
- end to end, both example tasks: a careful run must pass every check, and a sloppy run must fail exactly the checks its mistakes break
- demo mode: the write, snapshot and body-size limits (over REST and MCP), the timed reset, and the single image serving the UI next to the API and MCP

## Project layout

```text
api/
  app/
    main.py          FastAPI app: REST, sandbox endpoints, MCP mount
    mcp_server.py    MCP tools over the service layer
    services.py      every read and write, with validation and audit
    snapshot.py      dump, restore, diff
    demo.py          public-demo guardrails (DEMO_MODE)
    seed.py          deterministic world
    models.py        SQLAlchemy models
  tests/
web/                 React + Vite UI, served by nginx in Docker
examples/
  grade.py           grader (stdlib only)
  reference_agent.py scripted MCP agent, with --sloppy mode
  tasks/             example task definitions
docker-compose.yml   postgres + api + web
Dockerfile           single image for the hosted demo (UI + API + MCP, SQLite)
render.yaml          Render blueprint for the hosted demo
BUILD_LOG.md         what broke while building this, and how it was fixed
```

## Build log

[`BUILD_LOG.md`](BUILD_LOG.md) records the real problems hit while building this. Examples: MCP tools that hid error messages from the agent, a seed that quietly produced duplicate deals, and Host-header checks behind a proxy.
