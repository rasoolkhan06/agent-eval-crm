"""Snapshot, restore and diff of the sandbox "world" (all CRM + inbox tables).

This is the part a grader relies on: reset to a known state, let an agent act,
then ask exactly which rows it added, removed or changed.
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, delete, func, select, text
from sqlalchemy.orm import Session

from .clock import now
from .models import WORLD_MODELS, AuditEntry, Snapshot

World = dict[str, list[dict[str, Any]]]

BASELINE = "baseline"  # saved on first start; graders diff against it


def dump_world(db: Session) -> World:
    world: World = {}
    for model in WORLD_MODELS:
        rows = db.scalars(select(model).order_by(model.id)).all()
        world[model.__tablename__] = [r.to_dict() for r in rows]
    return world


def _coerce_row(model, row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for col in model.__table__.columns:
        value = out.get(col.name)
        if isinstance(value, str):
            if isinstance(col.type, DateTime):
                out[col.name] = datetime.fromisoformat(value)
            elif isinstance(col.type, Date):
                out[col.name] = date.fromisoformat(value)
    return out


def restore_world(db: Session, world: World) -> None:
    """Replace every world table with the given data and clear the audit log."""
    db.execute(delete(AuditEntry))
    for model in reversed(WORLD_MODELS):
        db.execute(delete(model))
    for model in WORLD_MODELS:
        rows = world.get(model.__tablename__, [])
        if rows:
            db.execute(model.__table__.insert(), [_coerce_row(model, r) for r in rows])
    db.flush()
    _reset_sequences(db)
    db.commit()


def _reset_sequences(db: Session) -> None:
    """Postgres keeps serial counters outside the table; realign them after bulk insert.
    SQLite needs nothing: it picks max(id) + 1."""
    if db.bind.dialect.name != "postgresql":
        return
    for model in [*WORLD_MODELS, AuditEntry]:
        table = model.__tablename__
        db.execute(
            text(
                f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {table}), 0) + 1, false)"
            )
        )


def save_snapshot(db: Session, name: str) -> Snapshot:
    snap = db.get(Snapshot, name)
    data = dump_world(db)
    if snap is None:
        snap = Snapshot(name=name, created_at=now(), data=data)
        db.add(snap)
    else:
        snap.data = data
        snap.created_at = now()
    db.commit()
    return snap


def diff_worlds(before: World, after: World, ignore: set[str] | None = None) -> dict[str, Any]:
    """Row-level diff keyed by table and id. Only tables with changes are returned."""
    ignore = ignore or set()
    result: dict[str, Any] = {}
    for table in sorted(set(before) | set(after)):
        old = {r["id"]: r for r in before.get(table, [])}
        new = {r["id"]: r for r in after.get(table, [])}
        added = [new[i] for i in sorted(new.keys() - old.keys())]
        removed = [old[i] for i in sorted(old.keys() - new.keys())]
        changed = []
        for i in sorted(old.keys() & new.keys()):
            fields = {
                k: {"before": old[i].get(k), "after": new[i].get(k)}
                for k in sorted(set(old[i]) | set(new[i]))
                if k not in ignore and old[i].get(k) != new[i].get(k)
            }
            if fields:
                changed.append({"id": i, "fields": fields})
        if added or removed or changed:
            result[table] = {"added": added, "removed": removed, "changed": changed}
    return result


def summarize_diff(diff: dict[str, Any]) -> dict[str, dict[str, int]]:
    return {
        table: {k: len(v) for k, v in parts.items()} for table, parts in diff.items()
    }


def list_snapshots(db: Session) -> list[dict[str, Any]]:
    rows = db.scalars(select(Snapshot).order_by(Snapshot.created_at))
    return [
        {
            "name": s.name,
            "created_at": s.created_at.isoformat(),
            "counts": {table: len(rows) for table, rows in s.data.items()},
        }
        for s in rows
    ]


def load_snapshot(db: Session, name: str) -> World | None:
    snap = db.get(Snapshot, name)
    return snap.data if snap else None


def world_counts(db: Session) -> dict[str, int]:
    return {m.__tablename__: db.scalar(select(func.count()).select_from(m)) for m in WORLD_MODELS}
