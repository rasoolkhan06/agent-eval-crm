"""FastAPI app: REST API for the UI and graders, sandbox controls, and the MCP
endpoint for agents, all over the same `services` layer.
"""

import asyncio
import os
import re
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import demo, services, snapshot
from .db import Base, engine, get_db, session_scope
from .mcp_server import build_mcp, mcp_http_app
from .models import DEAL_STAGES, FOLDERS, Company
from .seed import ME_EMAIL, ME_NAME, seed_world

SOURCE = "rest"
BASELINE = snapshot.BASELINE


def init_db() -> None:
    """Create tables; seed and save the baseline snapshot on an empty database."""
    Base.metadata.create_all(engine)
    with session_scope() as db:
        if db.scalar(select(Company.id).limit(1)) is None:
            seed_world(db)
        if snapshot.load_snapshot(db, BASELINE) is None:
            snapshot.save_snapshot(db, BASELINE)


# ---------------------------------------------------------------- request bodies


class ContactIn(BaseModel):
    first_name: str
    last_name: str
    email: str
    company_id: int | None = None
    phone: str | None = None
    title: str | None = None


class ContactPatch(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    company_id: int | None = None
    phone: str | None = None
    title: str | None = None


class DealIn(BaseModel):
    title: str
    company_id: int
    amount: int = 0
    stage: str = "lead"
    contact_id: int | None = None
    close_date: date | None = None
    owner: str = ME_NAME


class DealPatch(BaseModel):
    title: str | None = None
    amount: int | None = None
    stage: str | None = None
    owner: str | None = None
    close_date: date | None = None
    contact_id: int | None = None


class NoteIn(BaseModel):
    body: str
    deal_id: int | None = None
    contact_id: int | None = None


class TaskIn(BaseModel):
    title: str
    due_date: date | None = None
    deal_id: int | None = None
    contact_id: int | None = None


class EmailIn(BaseModel):
    to: list[str]
    subject: str
    body: str
    deal_id: int | None = None


class ReplyIn(BaseModel):
    body: str


class ReadIn(BaseModel):
    read: bool = True


class MoveIn(BaseModel):
    folder: str


class LabelsIn(BaseModel):
    add: list[str] = Field(default_factory=list)
    remove: list[str] = Field(default_factory=list)


class SnapshotIn(BaseModel):
    name: str


def _patch(model: BaseModel) -> dict:
    return model.model_dump(exclude_unset=True)


# ---------------------------------------------------------------- app


def create_app() -> FastAPI:
    mcp = build_mcp()
    mcp_app = mcp_http_app(mcp)  # must exist before session_manager is used

    demo_cfg = demo.settings()
    reset_clock = demo.ResetClock()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        init_db()
        resetter = None
        if demo_cfg and demo_cfg.reset_minutes > 0:
            every = timedelta(minutes=demo_cfg.reset_minutes)
            resetter = asyncio.create_task(demo.reset_loop(reset_clock, every))
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            if resetter:
                resetter.cancel()

    app = FastAPI(title="Agent Eval CRM", version="0.1.0", lifespan=lifespan)
    if demo_cfg:
        app.add_middleware(demo.BodyLimit, max_bytes=demo_cfg.max_body_bytes)

    @app.exception_handler(services.NotFound)
    async def not_found(_: Request, exc: services.NotFound):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(services.Invalid)
    async def invalid(_: Request, exc: services.Invalid):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    # ------------------------------------------------------------ meta

    @app.get("/api/health")
    def health(db: Session = Depends(get_db)):
        """Healthy only if the database answers. A check that skipped the database
        kept passing while every real request failed (see BUILD_LOG.md, entry 10)."""
        try:
            if db.get_bind().dialect.name == "postgresql":
                db.execute(text("SET LOCAL statement_timeout = '2s'"))  # fail fast, don't hang
            db.execute(text("SELECT 1"))
        except SQLAlchemyError as e:
            return JSONResponse(status_code=503, content={"ok": False, "database": type(e).__name__})
        return {"ok": True, "database": "ok"}

    @app.get("/api/meta")
    def meta():
        return {"me": {"name": ME_NAME, "email": ME_EMAIL}, "deal_stages": DEAL_STAGES,
                "folders": FOLDERS + ["sent"]}

    # ------------------------------------------------------------ companies & contacts

    @app.get("/api/companies")
    def list_companies(q: str | None = None, db: Session = Depends(get_db)):
        return services.list_companies(db, q=q)

    @app.get("/api/companies/{company_id}")
    def get_company(company_id: int, db: Session = Depends(get_db)):
        return services.get_company(db, company_id)

    @app.get("/api/contacts")
    def search_contacts(q: str | None = None, company_id: int | None = None, limit: int = 50,
                        db: Session = Depends(get_db)):
        return services.search_contacts(db, q=q, company_id=company_id, limit=limit)

    @app.get("/api/contacts/{contact_id}")
    def get_contact(contact_id: int, db: Session = Depends(get_db)):
        return services.get_contact(db, contact_id)

    @app.post("/api/contacts", status_code=201)
    def create_contact(body: ContactIn, db: Session = Depends(get_db)):
        return services.create_contact(db, SOURCE, body.model_dump(exclude_none=True))

    @app.patch("/api/contacts/{contact_id}")
    def update_contact(contact_id: int, body: ContactPatch, db: Session = Depends(get_db)):
        return services.update_contact(db, SOURCE, contact_id, _patch(body))

    # ------------------------------------------------------------ deals, notes, tasks

    @app.get("/api/deals")
    def list_deals(stage: str | None = None, company_id: int | None = None, owner: str | None = None,
                   db: Session = Depends(get_db)):
        return services.list_deals(db, stage=stage, company_id=company_id, owner=owner)

    @app.get("/api/deals/{deal_id}")
    def get_deal(deal_id: int, db: Session = Depends(get_db)):
        return services.get_deal(db, deal_id)

    @app.post("/api/deals", status_code=201)
    def create_deal(body: DealIn, db: Session = Depends(get_db)):
        return services.create_deal(db, SOURCE, body.model_dump(exclude_none=True))

    @app.patch("/api/deals/{deal_id}")
    def update_deal(deal_id: int, body: DealPatch, db: Session = Depends(get_db)):
        return services.update_deal(db, SOURCE, deal_id, _patch(body))

    @app.post("/api/notes", status_code=201)
    def add_note(body: NoteIn, db: Session = Depends(get_db)):
        return services.add_note(db, SOURCE, body.body, deal_id=body.deal_id, contact_id=body.contact_id)

    @app.get("/api/tasks")
    def list_tasks(done: bool | None = None, deal_id: int | None = None, db: Session = Depends(get_db)):
        return services.list_tasks(db, done=done, deal_id=deal_id)

    @app.post("/api/tasks", status_code=201)
    def create_task(body: TaskIn, db: Session = Depends(get_db)):
        return services.create_task(db, SOURCE, body.title, due_date=body.due_date,
                                    deal_id=body.deal_id, contact_id=body.contact_id)

    @app.post("/api/tasks/{task_id}/complete")
    def complete_task(task_id: int, db: Session = Depends(get_db)):
        return services.complete_task(db, SOURCE, task_id)

    # ------------------------------------------------------------ inbox

    @app.get("/api/threads")
    def list_threads(folder: str = "inbox", q: str | None = None, unread_only: bool = False,
                     label: str | None = None, deal_id: int | None = None, contact_id: int | None = None,
                     limit: int = 100, db: Session = Depends(get_db)):
        return services.list_threads(db, folder=None if folder == "all" else folder, q=q,
                                     unread_only=unread_only, label=label, deal_id=deal_id,
                                     contact_id=contact_id, limit=limit)

    @app.get("/api/threads/{thread_id}")
    def get_thread(thread_id: int, db: Session = Depends(get_db)):
        return services.get_thread(db, thread_id)

    @app.post("/api/emails", status_code=201)
    def send_email(body: EmailIn, db: Session = Depends(get_db)):
        return services.send_email(db, SOURCE, body.to, body.subject, body.body, deal_id=body.deal_id)

    @app.post("/api/threads/{thread_id}/reply", status_code=201)
    def reply(thread_id: int, body: ReplyIn, db: Session = Depends(get_db)):
        return services.reply(db, SOURCE, thread_id, body.body)

    @app.post("/api/threads/{thread_id}/read")
    def mark_read(thread_id: int, body: ReadIn, db: Session = Depends(get_db)):
        return services.mark_thread_read(db, SOURCE, thread_id, body.read)

    @app.post("/api/threads/{thread_id}/move")
    def move_thread(thread_id: int, body: MoveIn, db: Session = Depends(get_db)):
        return services.move_thread(db, SOURCE, thread_id, body.folder)

    @app.post("/api/threads/{thread_id}/labels")
    def set_labels(thread_id: int, body: LabelsIn, db: Session = Depends(get_db)):
        return services.set_labels(db, SOURCE, thread_id, add=body.add, remove=body.remove)

    # ------------------------------------------------------------ sandbox (graders)

    @app.get("/api/sandbox/state")
    def sandbox_state(db: Session = Depends(get_db)):
        cfg, next_reset = demo.settings(), reset_clock.next_reset_at
        return {
            "counts": snapshot.world_counts(db),
            "snapshots": snapshot.list_snapshots(db),
            "audit_entries": services.count_audit(db),
            "demo": None if cfg is None else {
                "reset_minutes": cfg.reset_minutes,
                "next_reset_at": next_reset.isoformat() if next_reset else None,
                "max_writes": cfg.max_writes,
            },
        }

    @app.get("/api/sandbox/snapshots")
    def list_snapshots(db: Session = Depends(get_db)):
        return snapshot.list_snapshots(db)

    @app.post("/api/sandbox/snapshots", status_code=201)
    def save_snapshot(body: SnapshotIn, db: Session = Depends(get_db)):
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", body.name):
            raise services.Invalid("name may use letters, digits, '_', '.', '-' (max 100)")
        if cfg := demo.settings():
            if body.name == BASELINE:
                raise services.Invalid("the baseline is read-only in the public demo")
            new = snapshot.load_snapshot(db, body.name) is None
            if new and demo.snapshot_count(db) >= cfg.max_snapshots:
                raise services.Invalid(f"demo limit: {cfg.max_snapshots} snapshots. "
                                       "Reuse a name, or wait for the timed reset.")
        snap = snapshot.save_snapshot(db, body.name)
        return {"name": snap.name, "created_at": snap.created_at.isoformat()}

    @app.post("/api/sandbox/reset")
    def reset(name: str = Query(BASELINE, alias="snapshot"), db: Session = Depends(get_db)):
        world = snapshot.load_snapshot(db, name)
        if world is None:
            raise services.NotFound(f"snapshot {name!r} not found")
        snapshot.restore_world(db, world)
        return {"reset_to": name, "counts": snapshot.world_counts(db)}

    @app.get("/api/sandbox/diff")
    def diff(against: str = BASELINE, ignore: str = "updated_at", db: Session = Depends(get_db)):
        """ignore: comma-separated field names to leave out (pass ignore= to compare every field)."""
        before = snapshot.load_snapshot(db, against)
        if before is None:
            raise services.NotFound(f"snapshot {against!r} not found")
        ignored = {f.strip() for f in ignore.split(",") if f.strip()}
        d = snapshot.diff_worlds(before, snapshot.dump_world(db), ignore=ignored)
        return {"against": against, "ignored_fields": sorted(ignored),
                "summary": snapshot.summarize_diff(d), "diff": d}

    @app.get("/api/sandbox/audit")
    def audit(limit: int = 200, source: Literal["rest", "mcp"] | None = None,
              db: Session = Depends(get_db)):
        return services.list_audit(db, limit=limit, source=source)

    # ------------------------------------------------------------ web UI (single-image deploy)

    # docker-compose serves the UI from nginx; the demo image serves the built
    # files from here instead, so one port carries UI, REST and MCP.
    static = Path(os.environ.get("STATIC_DIR") or "/nonexistent")
    if (static / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(static / "index.html", headers={"Cache-Control": "no-cache"})

    # MCP last: it is a catch-all mount, so the routes above match first.
    app.mount("/", mcp_app)
    return app


app = create_app()
