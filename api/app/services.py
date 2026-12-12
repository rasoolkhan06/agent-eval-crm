"""All reads and writes go through here, so REST, MCP and the UI behave identically
and every write lands in the audit log with its source.
"""

from datetime import date
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from . import demo
from .clock import now
from .models import (
    DEAL_STAGES,
    FOLDERS,
    AuditEntry,
    Company,
    Contact,
    Deal,
    Email,
    Note,
    Task,
    Thread,
)
from .seed import ME_EMAIL


class NotFound(Exception):
    pass


class Invalid(ValueError):
    pass


def _get(db: Session, model, id: int):
    obj = db.get(model, id)
    if obj is None:
        raise NotFound(f"{model.__tablename__[:-1]} {id} not found")
    return obj


def _audit(db: Session, source: str, action: str, obj, before: dict | None) -> None:
    limit = demo.write_limit()
    if limit is not None and count_audit(db) >= limit:
        # Callers commit after this, so raising here rolls the write back.
        raise Invalid(f"demo limit: {limit} changes since the last reset. "
                      "Reset the sandbox (Sandbox tab) to keep going.")
    db.add(
        AuditEntry(
            ts=now(),
            source=source,
            action=action,
            entity=obj.__tablename__,
            entity_id=obj.id,
            before=before,
            after=obj.to_dict(),
        )
    )


def _parse_date(value: Any) -> date | None:
    if value is None or isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as e:
        raise Invalid(f"bad date {value!r}, expected YYYY-MM-DD") from e


def _check_ref(db: Session, model, id: int | None) -> None:
    if id is not None:
        _get(db, model, id)


# ---------------------------------------------------------------- companies


def list_companies(db: Session, q: str | None = None) -> list[dict]:
    stmt = select(Company).order_by(Company.name)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Company.name.ilike(like), Company.domain.ilike(like)))
    return [c.to_dict() for c in db.scalars(stmt)]


def get_company(db: Session, id: int) -> dict:
    company = _get(db, Company, id)
    contacts = db.scalars(select(Contact).where(Contact.company_id == id).order_by(Contact.id))
    deals = db.scalars(select(Deal).where(Deal.company_id == id).order_by(Deal.id))
    return {
        **company.to_dict(),
        "contacts": [c.to_dict() for c in contacts],
        "deals": [d.to_dict() for d in deals],
    }


# ---------------------------------------------------------------- contacts


def search_contacts(db: Session, q: str | None = None, company_id: int | None = None, limit: int = 50) -> list[dict]:
    stmt = select(Contact, Company.name).outerjoin(Company).order_by(Contact.last_name, Contact.first_name)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                Contact.first_name.ilike(like),
                Contact.last_name.ilike(like),
                Contact.email.ilike(like),
                Company.name.ilike(like),
                (Contact.first_name + " " + Contact.last_name).ilike(like),
            )
        )
    if company_id is not None:
        stmt = stmt.where(Contact.company_id == company_id)
    return [{**c.to_dict(), "company_name": name} for c, name in db.execute(stmt.limit(limit))]


def get_contact(db: Session, id: int) -> dict:
    contact = _get(db, Contact, id)
    company = db.get(Company, contact.company_id) if contact.company_id else None
    deals = db.scalars(select(Deal).where(Deal.contact_id == id).order_by(Deal.id))
    notes = db.scalars(select(Note).where(Note.contact_id == id).order_by(Note.created_at))
    tasks = db.scalars(select(Task).where(Task.contact_id == id).order_by(Task.id))
    return {
        **contact.to_dict(),
        "company": company.to_dict() if company else None,
        "deals": [d.to_dict() for d in deals],
        "notes": [n.to_dict() for n in notes],
        "tasks": [t.to_dict() for t in tasks],
        "threads": list_threads(db, folder=None, contact_id=id),
    }


CONTACT_FIELDS = {"company_id", "first_name", "last_name", "email", "phone", "title"}


def create_contact(db: Session, source: str, data: dict) -> dict:
    for key in ("first_name", "last_name", "email"):
        if not data.get(key):
            raise Invalid(f"{key} is required")
    _check_ref(db, Company, data.get("company_id"))
    if db.scalar(select(Contact).where(Contact.email == data["email"])):
        raise Invalid(f"a contact with email {data['email']} already exists")
    contact = Contact(**{k: v for k, v in data.items() if k in CONTACT_FIELDS}, created_at=now())
    db.add(contact)
    db.flush()
    _audit(db, source, "create_contact", contact, None)
    db.commit()
    return contact.to_dict()


def update_contact(db: Session, source: str, id: int, fields: dict) -> dict:
    contact = _get(db, Contact, id)
    unknown = set(fields) - CONTACT_FIELDS
    if unknown:
        raise Invalid(f"cannot update {sorted(unknown)}")
    if "company_id" in fields:
        _check_ref(db, Company, fields["company_id"])
    before = contact.to_dict()
    for k, v in fields.items():
        setattr(contact, k, v)
    _audit(db, source, "update_contact", contact, before)
    db.commit()
    return contact.to_dict()


# ---------------------------------------------------------------- deals


def list_deals(db: Session, stage: str | None = None, company_id: int | None = None, owner: str | None = None) -> list[dict]:
    stmt = select(Deal, Company.name).join(Company).order_by(Deal.id)
    if stage:
        stmt = stmt.where(Deal.stage == stage)
    if company_id is not None:
        stmt = stmt.where(Deal.company_id == company_id)
    if owner:
        stmt = stmt.where(Deal.owner == owner)
    return [{**d.to_dict(), "company_name": name} for d, name in db.execute(stmt)]


def get_deal(db: Session, id: int) -> dict:
    deal = _get(db, Deal, id)
    return {
        **deal.to_dict(),
        "company": _get(db, Company, deal.company_id).to_dict(),
        "contact": db.get(Contact, deal.contact_id).to_dict() if deal.contact_id else None,
        "notes": [n.to_dict() for n in db.scalars(select(Note).where(Note.deal_id == id).order_by(Note.created_at))],
        "tasks": [t.to_dict() for t in db.scalars(select(Task).where(Task.deal_id == id).order_by(Task.id))],
        "threads": list_threads(db, folder=None, deal_id=id),
    }


DEAL_FIELDS = {"title", "amount", "stage", "owner", "close_date", "contact_id"}


def _validate_deal_fields(db: Session, fields: dict) -> dict:
    fields = dict(fields)
    if "stage" in fields and fields["stage"] not in DEAL_STAGES:
        raise Invalid(f"stage must be one of {DEAL_STAGES}")
    if "amount" in fields and (not isinstance(fields["amount"], int) or fields["amount"] < 0):
        raise Invalid("amount must be a non-negative integer")
    if "close_date" in fields:
        fields["close_date"] = _parse_date(fields["close_date"])
    if "contact_id" in fields:
        _check_ref(db, Contact, fields["contact_id"])
    return fields


def create_deal(db: Session, source: str, data: dict) -> dict:
    if not data.get("title") or data.get("company_id") is None:
        raise Invalid("title and company_id are required")
    _check_ref(db, Company, data["company_id"])
    fields = _validate_deal_fields(db, {k: v for k, v in data.items() if k in DEAL_FIELDS})
    ts = now()
    deal = Deal(
        company_id=data["company_id"],
        **{"stage": "lead", "amount": 0, "owner": "Sam Rivera", **fields},
        created_at=ts,
        updated_at=ts,
    )
    db.add(deal)
    db.flush()
    _audit(db, source, "create_deal", deal, None)
    db.commit()
    return deal.to_dict()


def update_deal(db: Session, source: str, id: int, fields: dict) -> dict:
    deal = _get(db, Deal, id)
    unknown = set(fields) - DEAL_FIELDS
    if unknown:
        raise Invalid(f"cannot update {sorted(unknown)}")
    fields = _validate_deal_fields(db, fields)
    before = deal.to_dict()
    for k, v in fields.items():
        setattr(deal, k, v)
    deal.updated_at = now()
    _audit(db, source, "update_deal", deal, before)
    db.commit()
    return deal.to_dict()


# ---------------------------------------------------------------- notes & tasks


def add_note(db: Session, source: str, body: str, deal_id: int | None = None,
             contact_id: int | None = None, author: str = "Sam Rivera") -> dict:
    if not body or not body.strip():
        raise Invalid("body is required")
    if deal_id is None and contact_id is None:
        raise Invalid("a note needs a deal_id or a contact_id")
    _check_ref(db, Deal, deal_id)
    _check_ref(db, Contact, contact_id)
    note = Note(deal_id=deal_id, contact_id=contact_id, body=body, author=author, created_at=now())
    db.add(note)
    db.flush()
    _audit(db, source, "add_note", note, None)
    db.commit()
    return note.to_dict()


def list_tasks(db: Session, done: bool | None = None, deal_id: int | None = None) -> list[dict]:
    stmt = select(Task).order_by(Task.due_date, Task.id)
    if done is not None:
        stmt = stmt.where(Task.done == done)
    if deal_id is not None:
        stmt = stmt.where(Task.deal_id == deal_id)
    return [t.to_dict() for t in db.scalars(stmt)]


def create_task(db: Session, source: str, title: str, due_date: str | None = None,
                deal_id: int | None = None, contact_id: int | None = None) -> dict:
    if not title or not title.strip():
        raise Invalid("title is required")
    _check_ref(db, Deal, deal_id)
    _check_ref(db, Contact, contact_id)
    task = Task(title=title, due_date=_parse_date(due_date), deal_id=deal_id,
                contact_id=contact_id, done=False, created_at=now())
    db.add(task)
    db.flush()
    _audit(db, source, "create_task", task, None)
    db.commit()
    return task.to_dict()


def complete_task(db: Session, source: str, id: int) -> dict:
    task = _get(db, Task, id)
    before = task.to_dict()
    task.done = True
    _audit(db, source, "complete_task", task, before)
    db.commit()
    return task.to_dict()


# ---------------------------------------------------------------- inbox


def list_threads(db: Session, folder: str | None = "inbox", q: str | None = None, unread_only: bool = False,
                 label: str | None = None, deal_id: int | None = None, contact_id: int | None = None,
                 limit: int = 100) -> list[dict]:
    stmt = select(Thread).order_by(Thread.updated_at.desc(), Thread.id.desc())
    if folder == "sent":
        stmt = stmt.where(Thread.id.in_(select(Email.thread_id).where(Email.direction == "outbound")))
    elif folder:
        if folder not in FOLDERS:
            raise Invalid(f"folder must be one of {FOLDERS + ['sent']}")
        stmt = stmt.where(Thread.folder == folder)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                Thread.subject.ilike(like),
                Thread.id.in_(select(Email.thread_id).where(or_(Email.body.ilike(like), Email.from_addr.ilike(like)))),
            )
        )
    if deal_id is not None:
        stmt = stmt.where(Thread.deal_id == deal_id)
    if contact_id is not None:
        stmt = stmt.where(Thread.contact_id == contact_id)
    threads = list(db.scalars(stmt))
    if label:
        threads = [t for t in threads if label in (t.labels or [])]  # JSON contains differs per dialect

    if not threads:
        return []
    ids = [t.id for t in threads]
    stats = {
        tid: (count, unread)
        for tid, count, unread in db.execute(
            select(
                Email.thread_id,
                func.count(Email.id),
                func.sum(case((Email.is_read.is_(False), 1), else_=0)),
            )
            .where(Email.thread_id.in_(ids))
            .group_by(Email.thread_id)
        )
    }
    last = {}
    for e in db.scalars(select(Email).where(Email.thread_id.in_(ids)).order_by(Email.sent_at)):
        last[e.thread_id] = e

    out = []
    for t in threads:
        count, unread = stats.get(t.id, (0, 0))
        if unread_only and not unread:
            continue
        e = last.get(t.id)
        out.append({
            **t.to_dict(),
            "message_count": count,
            "unread_count": int(unread or 0),
            "last_from": e.from_addr if e else None,
            "snippet": (e.body[:140] if e else ""),
        })
    return out[:limit]


def get_thread(db: Session, id: int) -> dict:
    thread = _get(db, Thread, id)
    emails = db.scalars(select(Email).where(Email.thread_id == id).order_by(Email.sent_at, Email.id))
    return {**thread.to_dict(), "emails": [e.to_dict() for e in emails]}


def _contact_for(db: Session, address: str) -> Contact | None:
    return db.scalar(select(Contact).where(func.lower(Contact.email) == address.lower()))


def send_email(db: Session, source: str, to: list[str], subject: str, body: str,
               deal_id: int | None = None) -> dict:
    if not to or not all("@" in a for a in to):
        raise Invalid("to must be a list of email addresses")
    if not subject or not body:
        raise Invalid("subject and body are required")
    _check_ref(db, Deal, deal_id)
    contact = _contact_for(db, to[0])
    ts = now()
    thread = Thread(subject=subject, contact_id=contact.id if contact else None, deal_id=deal_id,
                    folder="inbox", labels=[], updated_at=ts)
    db.add(thread)
    db.flush()
    email = Email(thread_id=thread.id, direction="outbound", from_addr=ME_EMAIL, to_addrs=to,
                  body=body, is_read=True, sent_at=ts)
    db.add(email)
    db.flush()
    _audit(db, source, "create_thread", thread, None)
    _audit(db, source, "send_email", email, None)
    db.commit()
    return get_thread(db, thread.id)


def reply(db: Session, source: str, thread_id: int, body: str) -> dict:
    thread = _get(db, Thread, thread_id)
    if not body or not body.strip():
        raise Invalid("body is required")
    emails = list(db.scalars(select(Email).where(Email.thread_id == thread_id).order_by(Email.sent_at, Email.id)))
    inbound = [e for e in emails if e.direction == "inbound"]
    to = [inbound[-1].from_addr] if inbound else emails[-1].to_addrs
    ts = now()
    email = Email(thread_id=thread_id, direction="outbound", from_addr=ME_EMAIL, to_addrs=to,
                  body=body, is_read=True, sent_at=ts)
    db.add(email)
    before = thread.to_dict()
    thread.updated_at = ts
    db.flush()
    _audit(db, source, "send_email", email, None)
    _audit(db, source, "update_thread", thread, before)
    db.commit()
    return get_thread(db, thread_id)


def mark_thread_read(db: Session, source: str, thread_id: int, read: bool = True) -> dict:
    _get(db, Thread, thread_id)
    for e in db.scalars(select(Email).where(Email.thread_id == thread_id, Email.is_read != read)):
        before = e.to_dict()
        e.is_read = read
        _audit(db, source, "mark_read" if read else "mark_unread", e, before)
    db.commit()
    return get_thread(db, thread_id)


def move_thread(db: Session, source: str, thread_id: int, folder: str) -> dict:
    if folder not in FOLDERS:
        raise Invalid(f"folder must be one of {FOLDERS}")
    thread = _get(db, Thread, thread_id)
    before = thread.to_dict()
    thread.folder = folder
    _audit(db, source, "move_thread", thread, before)
    db.commit()
    return thread.to_dict()


def set_labels(db: Session, source: str, thread_id: int, add: list[str] | None = None,
               remove: list[str] | None = None) -> dict:
    thread = _get(db, Thread, thread_id)
    before = thread.to_dict()
    labels = [l for l in (thread.labels or []) if l not in set(remove or [])]
    for l in add or []:
        if l not in labels:
            labels.append(l)
    thread.labels = labels
    _audit(db, source, "set_labels", thread, before)
    db.commit()
    return thread.to_dict()


# ---------------------------------------------------------------- audit


def list_audit(db: Session, limit: int = 200, source: str | None = None) -> list[dict]:
    stmt = select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit)
    if source:
        stmt = stmt.where(AuditEntry.source == source)
    return [r.to_dict() for r in db.scalars(stmt)]


def count_audit(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(AuditEntry)) or 0
