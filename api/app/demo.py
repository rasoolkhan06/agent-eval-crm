"""Guardrails for the public demo, on only when DEMO_MODE is set.

The hosted demo is one shared world with no login, so anyone (or any agent) can
write to it. These limits keep it small and self-healing:

- the world resets to the baseline on a timer, and extra snapshots are dropped;
- the baseline snapshot can't be overwritten;
- writes per reset window, snapshot count and request body size are capped.

Settings are read from the environment on each call so tests can change them.
"""

import asyncio
import os
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select

from . import snapshot
from .clock import now
from .db import session_scope
from .models import Snapshot


@dataclass(frozen=True)
class DemoSettings:
    reset_minutes: float
    max_writes: int
    max_snapshots: int
    max_body_bytes: int


def settings() -> DemoSettings | None:
    if os.environ.get("DEMO_MODE", "").strip().lower() not in {"1", "true", "yes", "on"}:
        return None
    env = os.environ.get
    return DemoSettings(
        reset_minutes=float(env("DEMO_RESET_MINUTES", "60")),
        max_writes=int(env("DEMO_MAX_WRITES", "1000")),
        max_snapshots=int(env("DEMO_MAX_SNAPSHOTS", "20")),
        max_body_bytes=int(env("DEMO_MAX_BODY_BYTES", "65536")),
    )


def write_limit() -> int | None:
    cfg = settings()
    return cfg.max_writes if cfg else None


def snapshot_count(db) -> int:
    return db.scalar(select(func.count()).select_from(Snapshot)) or 0


# ---------------------------------------------------------------- timed reset


@dataclass
class ResetClock:
    next_reset_at: datetime | None = None


def reset_world() -> None:
    """Back to the baseline, and drop every snapshot except the baseline."""
    with session_scope() as db:
        snapshot.restore_world(db, snapshot.load_snapshot(db, snapshot.BASELINE))
        db.execute(delete(Snapshot).where(Snapshot.name != snapshot.BASELINE))
        db.commit()


async def reset_loop(clock: ResetClock, every: timedelta) -> None:
    while True:
        clock.next_reset_at = now() + every
        await asyncio.sleep(every.total_seconds())
        await asyncio.to_thread(reset_world)


# ---------------------------------------------------------------- body size


class BodyLimit:
    """Pure ASGI (not BaseHTTPMiddleware, which buffers streamed responses and
    would break MCP's streamable HTTP). Rejects request bodies over max_bytes with
    413. Bodies without Content-Length are read up to the limit, then replayed."""

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            return await self.app(scope, receive, send)

        length = dict(scope["headers"]).get(b"content-length")
        if length is not None:
            if int(length) > self.max_bytes:
                return await self._too_large(send)
            return await self.app(scope, receive, send)

        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunks.append(message.get("body", b""))
            size += len(chunks[-1])
            if size > self.max_bytes:
                return await self._too_large(send)
            if not message.get("more_body"):
                break

        body, replayed = b"".join(chunks), False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        return await self.app(scope, replay, send)

    async def _too_large(self, send):
        payload = f'{{"detail":"request body over {self.max_bytes} bytes (demo limit)"}}'.encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length", str(len(payload)).encode())]})
        await send({"type": "http.response.body", "body": payload})
