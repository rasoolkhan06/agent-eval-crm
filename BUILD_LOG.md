# Build log

What broke while building Agent Gym CRM, why, and how it was fixed. Newest last.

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

**Status:** the compose stack is written and its parts were tested separately: production build, MCP host and origin checks with the compose settings. The first full `docker compose up` on Postgres is still pending.

## 8. Small ones

- `app/` had no `__init__.py`, so its relative imports would fail. Caught while reading the code before the first run.
- `tsc` failed on `process` in `vite.config.ts` (no Node types). Vite compiles its own config, so the app typecheck now covers only `src/`.
