# Build log

What broke while building Agent Eval CRM, why, and how it was fixed. Newest last.

## 1. MCP tools hid the real error from the agent

**Symptom:** found by reading the MCP SDK (v2.3) source before the first run. If a tool raises anything other than `ToolError`, the SDK treats it as a crash and sends the agent only `Error executing tool get_deal`, with no reason.

**Why it matters:** an agent that asks for deal 999 or an invalid stage can't recover if it never learns why the call failed.

**Fix:** every tool calls the services through one helper that converts the domain errors (`NotFound`, `Invalid`) into `ToolError`. The agent now gets `deal 999 not found`. A test covers it.

## 2. The MCP session manager can only start once

**Symptom:** `StreamableHTTPSessionManager.run() can only be called once per instance`. Each test client runs the app's startup again, which reuses the same MCP server.

**Fix:** `create_app()` builds a fresh MCP server for every app instead of using a module-level one. Production still creates exactly one.

## 3. A bare `localhost` Host header was rejected by MCP

**Symptom:** the SDK's DNS-rebinding check matches `localhost:*` only when the Host header has a port. Behind nginx on port 80 the browser sends `Host: localhost`, which would get `421 Invalid Host header`.

**Fix:** `MCP_ALLOWED_HOSTS` lists both forms (`localhost,localhost:*,…`). Verified with real requests: same-site hosts are accepted, `evil.example` gets 421, and a forged `Origin` (including the lookalike `localhost.evil.example`) gets 403.

**Side note:** my first origin test said a forged origin got through. The bug was in the test, not the server: zsh does not split `${2:+-H "Origin: $2"}` into separate words, so curl never sent the header. Re-run with explicit headers, the check held.

## 4. The seed made two identical deals per company

**Symptom:** the task "handle the Garcia-James discount" had two correct-looking answers. Deals 9 and 21 were both Garcia-James, Starter, $6,000, same contact, same stage. Also, every proposal-stage deal belonged to Jordan, none to Sam, the sandbox user.

**Why:** deal `i` took company `i % 12`, stage `i % 6` and owner `i % 3`. Since 12 is a multiple of 6 and of 3, deals `i` and `i + 12` always shared company, stage and owner.

**Fix:** the second round of deals is shifted one stage, and owners rotate in blocks of four, independently of stage. Now no company has two deals in the same stage, and each stage has a mix of owners. The example task uses the side effect: Mcclain, Miller and Henderson has one deal at proposal and one at negotiation, so an agent that grabs the wrong deal gets caught.

## 5. Tools returning `dict` sent no structured output

**Symptom:** the reference agent crashed with `'NoneType' object is not subscriptable` after `get_company`. Tools annotated `-> dict` returned JSON text only, with `structured_content = None` and no output schema.

**Fix:** annotate returns as `dict[str, Any]` and `list[dict[str, Any]]`. The SDK then sends structured content and publishes an output schema, which also helps real agents.

## 6. Loading the grader in tests broke `@dataclass`

**Symptom:** `AttributeError: 'NoneType' object has no attribute '__dict__'` when the test loaded `examples/grade.py` with `importlib`.

**Why:** with `from __future__ import annotations`, `@dataclass` looks the module up in `sys.modules`, and a module loaded from a file path is not registered there by default.

**Fix:** register the module in `sys.modules` before executing it.

## 7. Environment: Docker Desktop belonged to another macOS account

**Symptom:** `Cannot connect to the Docker daemon at unix:///Users/rasoolkhan/.docker/run/docker.sock`.

**Why:** on this managed Mac, Docker Desktop was already running under a second account. Docker Desktop allows one instance per machine, and the socket under this account was stale.

**Fix:** quit Docker Desktop in the other account and start it in this one. The first `docker compose up` then found entry 8.

## 8. The seed crashed on Postgres: emails before their threads

**Symptom:** the first `docker compose up` failed at startup with `ForeignKeyViolation: insert or update on table "emails" violates foreign key constraint "emails_thread_id_fkey"`. All 18 tests had passed on SQLite.

**Why:** two things hid it.
- The models declare foreign keys but no `relationship()`s. SQLAlchemy orders inserts across tables only through relationships, so one big flush wrote emails before threads.
- SQLite ignores foreign keys unless `PRAGMA foreign_keys=ON` is set on each connection, so the tests accepted the bad order.

**Fix:** turn on foreign-key enforcement for every SQLite engine. That made all 18 tests fail locally with the same error, which confirmed the cause. Then the seed flushes each table group in dependency order. Tests pass with enforcement on.

**Verified on the full stack:** Postgres 16, the API and nginx in Docker.
- The careful reference agent scores 8/8 over MCP through the nginx proxy.
- After a reset the same run produces the same ids, so the Postgres sequence realignment works.
- The sloppy agent is caught.
- Data survives an API restart.

## 9. Times were off by the server's time zone

**Symptom:** after moving to Docker, a reply sent at 4:50 PM (IST) showed as 11:20 AM.

**Why:** the API stored naive timestamps from the server's local clock. That's IST on the Mac and UTC in the container. The browser read naive timestamps as its own local time. A second bug was hiding next to it: plain dates such as a deal's close date were parsed as UTC midnight, so anyone west of UTC would have seen them a day early.

**Fix:**
- The API always records UTC, whatever the server's zone. A frozen time with an offset is converted to UTC.
- The UI reads timestamps as UTC and shows them in the viewer's local time, and shows plain dates unshifted.
- The stored format is unchanged, so existing snapshots and diffs still compare correctly.
- Checked in headless Chrome emulating two zones: the same reply shows 4:50 PM in Kolkata and 3:20 AM in Los Angeles, and close dates match the stored date in both.

## 10. Docker froze when the Mac's disk filled up

**Symptom:** in the middle of real-agent testing, `POST /api/sandbox/reset` returned 500, then every endpoint that touches the database did too. Only `/api/health` still answered. Every `docker` command hung.

**Why:** the Mac's data volume was at 100% (2.7 GB free). Docker's VM disk grows on the host's disk, and its writes starved. Postgres logged a checkpoint that took 25.7 s to write 51 buffers, 15 seconds before Docker's engine stopped answering.

**Fix:** freed disk space and restarted Docker Desktop. Its backend ignored a normal quit and had to be killed. Postgres recovered cleanly from its write-ahead log. Nothing was lost: the failed reset runs in one transaction and was rolled back.

**Lesson:** when every database call fails but the health check passes, check the host before the code.

**Follow-up fixes:**
- `/api/health` now runs `SELECT 1`, with a 2-second statement timeout on Postgres. It returns 503 when the database fails, and Docker marks the API unhealthy.
- All three services got `restart: unless-stopped`. Testing the health check turned up a second gap: an API started while the database was down exited at startup and stayed down. Now it retries and recovers once the database is back. Verified by stopping and starting the database container.

## 11. The first live grading run never reset the world

**Symptom.** Against the hosted demo, every `grade.py` call failed with `CERTIFICATE_VERIFY_FAILED`, yet the reference agents ran and changed data. The last run crashed with `StopIteration`: the newsletter thread it wanted was already archived.

**Cause.** The grader uses only the standard library, and the python.org build of Python on macOS ships without CA certificates, so `urllib` could not verify any HTTPS site. The MCP client uses httpx, which carries its own CA bundle (certifi), so the agents connected fine. Each failed reset left the previous run's changes in place, and the runs piled up on one dirty world.

**Fix.** Ran again with `SSL_CERT_FILE=$(python -m certifi)`: 8/8 on both tasks, and the sloppy runs failed 3 and 4 checks, the same as locally. `grade.py` now explains the fix when it sees this error. Lesson: when a reset fails, don't let the agent run.

## 12. Small ones

- `app/` had no `__init__.py`, so its relative imports would fail. Caught while reading the code before the first run.
- `tsc` failed on `process` in `vite.config.ts` (no Node types). Vite compiles its own config, so the app typecheck now covers only `src/`.
- The demo's "next reset" time read `0:58` in headless Chrome. It used the browser's locale, while every other time in the UI uses a fixed en-US format. Both now go through one `fmtTime`.
- The single-image demo answered `/favicon.ico` with 404, because the MCP mount catches every unknown path. The page now carries an inline SVG icon, so the browser never asks.
