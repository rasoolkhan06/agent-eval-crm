#!/usr/bin/env python3
"""Grade an agent run against a task, using the sandbox diff.

    python examples/grade.py reset                               # back to the baseline
    python examples/grade.py prompt examples/tasks/discount_reply.json
    #   ... let the agent work through MCP ...
    python examples/grade.py check examples/tasks/discount_reply.json [--json]

`check` fetches GET /api/sandbox/diff and evaluates the task's checks against it.
Exit code 0 when every check passes, 1 otherwise. Standard library only.

Check types (all ids are stable because the seed is deterministic):

  changed    a row's field changed:      {"table", "id", "field", "to"? , "from"?, "includes"?}
  added      a matching row was added:   {"table", "where"?: {field: value}, "contains"?: {field: text}, "min"?}
  unchanged  no added/removed/changed rows in a table, optionally ignoring some ids:
                                         {"table", "except"?: [ids]}
  forbid     no row had field set to value: {"table", "field", "to"}
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

DEFAULT_API = "http://localhost:8000"


@dataclass
class Result:
    name: str
    passed: bool
    detail: str


# ------------------------------------------------------------------ checks


def _table(diff: dict, table: str) -> dict:
    return diff.get(table, {"added": [], "removed": [], "changed": []})


def _text(v: Any) -> str:
    return (v if isinstance(v, str) else json.dumps(v)).lower()


def check_changed(diff: dict, c: dict) -> tuple[bool, str]:
    rows = [r for r in _table(diff, c["table"])["changed"] if r["id"] == c["id"]]
    change = rows[0]["fields"].get(c["field"]) if rows else None
    if change is None:
        return False, f"{c['table']} #{c['id']}.{c['field']} did not change"
    before, after = change["before"], change["after"]
    if "from" in c and before != c["from"]:
        return False, f"was {before!r}, expected it to start as {c['from']!r}"
    if "to" in c and after != c["to"]:
        return False, f"changed to {after!r}, expected {c['to']!r}"
    if "includes" in c and c["includes"] not in (after or []):
        return False, f"{after!r} does not include {c['includes']!r}"
    return True, f"{before!r} -> {after!r}"


def check_added(diff: dict, c: dict) -> tuple[bool, str]:
    where, contains, need = c.get("where", {}), c.get("contains", {}), c.get("min", 1)
    added = _table(diff, c["table"])["added"]

    def matches(row: dict) -> bool:
        if any(row.get(k) != v for k, v in where.items()):
            return False
        return all(text.lower() in _text(row.get(k)) for k, text in contains.items())

    hits = [r for r in added if matches(r)]
    if len(hits) >= need:
        return True, f"{len(hits)} matching row(s): ids {[r['id'] for r in hits]}"
    near = [r for r in added if all(r.get(k) == v for k, v in where.items())]
    hint = f"; {len(near)} added row(s) match `where` but not `contains`" if near and contains else ""
    return False, f"found {len(hits)} matching added {c['table']} row(s), need {need}{hint}"


def check_unchanged(diff: dict, c: dict) -> tuple[bool, str]:
    t, allowed = _table(diff, c["table"]), set(c.get("except", []))
    touched = sorted(
        {r["id"] for r in t["added"] + t["removed"]} | {r["id"] for r in t["changed"]}
    )
    stray = [i for i in touched if i not in allowed]
    if stray:
        return False, f"unexpected changes to {c['table']} ids {stray}"
    return True, "no unexpected changes"


def check_forbid(diff: dict, c: dict) -> tuple[bool, str]:
    bad = [r["id"] for r in _table(diff, c["table"])["changed"]
           if c["field"] in r["fields"] and r["fields"][c["field"]]["after"] == c["to"]]
    if bad:
        return False, f"{c['table']} ids {bad} had {c['field']} set to {c['to']!r}"
    return True, f"no {c['table']}.{c['field']} set to {c['to']!r}"


CHECKS = {"changed": check_changed, "added": check_added, "unchanged": check_unchanged, "forbid": check_forbid}


def grade(task: dict, diff: dict) -> list[Result]:
    """Evaluate every check in `task` against a diff (the `diff` key of the API response)."""
    results = []
    for c in task["checks"]:
        fn = CHECKS.get(c["type"])
        if fn is None:
            results.append(Result(c.get("name", c["type"]), False, f"unknown check type {c['type']!r}"))
            continue
        passed, detail = fn(diff, c)
        results.append(Result(c.get("name", c["type"]), passed, detail))
    return results


# ------------------------------------------------------------------ API


def _call(api: str, method: str, path: str, params: dict | None = None) -> Any:
    url = api.rstrip("/") + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {url} failed: {e.code} {e.read().decode()[:200]}")
    except urllib.error.URLError as e:
        hint = ""
        if "CERTIFICATE_VERIFY_FAILED" in str(e.reason):
            # python.org builds on macOS ship without CA certificates.
            hint = ("\nPython has no CA certificates. On macOS run 'Install Certificates.command' "
                    "from your Python folder, or set SSL_CERT_FILE to a CA bundle "
                    "(e.g. SSL_CERT_FILE=$(python -m certifi)).")
        sys.exit(f"cannot reach the sandbox at {api}: {e.reason}{hint}")


def load_task(path: str) -> dict:
    return json.loads(Path(path).read_text())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--api", default=DEFAULT_API, help=f"sandbox base URL (default {DEFAULT_API})")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("reset", help="reset the world to a snapshot")
    r.add_argument("--snapshot", default="baseline")
    p = sub.add_parser("prompt", help="print the instruction to give the agent")
    p.add_argument("task")
    c = sub.add_parser("check", help="grade the current world against a task")
    c.add_argument("task")
    c.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()

    if args.cmd == "reset":
        out = _call(args.api, "POST", "/api/sandbox/reset", {"snapshot": args.snapshot})
        print(f"reset to {out['reset_to']}")
        return 0

    task = load_task(args.task)
    if args.cmd == "prompt":
        print(task["prompt"])
        return 0

    response = _call(args.api, "GET", "/api/sandbox/diff", {"against": task.get("against", "baseline")})
    results = grade(task, response["diff"])
    passed = sum(r.passed for r in results)
    ok = passed == len(results)

    if args.json:
        print(json.dumps({"task": task["id"], "passed": ok, "score": passed / len(results),
                          "results": [asdict(r) for r in results], "summary": response["summary"]}, indent=2))
    else:
        print(f"task: {task['id']}")
        for r in results:
            print(f"  {'PASS' if r.passed else 'FAIL'}  {r.name}: {r.detail}")
        print(f"score: {passed}/{len(results)}  ({'passed' if ok else 'failed'})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
