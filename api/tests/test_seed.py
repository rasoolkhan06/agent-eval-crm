from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base, enforce_sqlite_foreign_keys
from app.models import DEAL_STAGES
from app.seed import seed_world
from app.snapshot import dump_world


def _fresh_world():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    enforce_sqlite_foreign_keys(engine)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        seed_world(db)
        return dump_world(db)


def test_seed_is_deterministic():
    assert _fresh_world() == _fresh_world()


def test_seed_covers_every_stage_and_links_records():
    world = _fresh_world()
    assert {d["stage"] for d in world["deals"]} == set(DEAL_STAGES)
    contact_ids = {c["id"] for c in world["contacts"]}
    assert all(d["contact_id"] in contact_ids for d in world["deals"])
    deal_threads = [t for t in world["threads"] if t["deal_id"]]
    assert len(deal_threads) == len(world["deals"])
    discount = [e for e in world["emails"] if "10% discount" in e["body"]]
    assert len(discount) == sum(d["stage"] == "proposal" for d in world["deals"]) > 0
    assert all(e["from_addr"].endswith(".test") for e in world["emails"])
