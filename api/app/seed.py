"""Deterministic seed data. Same input, same world, every run.

The sandbox user is Sam Rivera, an account executive at Northpeak (a fictional
analytics vendor). Customer companies, contacts, deals and email threads all
point at each other, so tasks like "find the email where X asked for a discount
and move that deal to negotiation" have one correct answer.
"""

import random
import re
from datetime import date, datetime, timedelta

from faker import Faker
from sqlalchemy.orm import Session

from .models import DEAL_STAGES, Company, Contact, Deal, Email, Note, Task, Thread
from .snapshot import _reset_sequences

SEED = 42
BASE_TIME = datetime(2026, 11, 2, 9, 0, 0)

ME_NAME = "Sam Rivera"
ME_EMAIL = "sam@northpeak.test"
REPS = [ME_NAME, "Priya Nair", "Jordan Lee"]
PLANS = {"Starter": 6_000, "Growth": 24_000, "Enterprise": 90_000}
INDUSTRIES = ["Logistics", "Healthcare", "Retail", "Fintech", "Manufacturing", "Education"]

N_COMPANIES = 12
N_CONTACTS = 40
N_DEALS = 24

# One inbound email per deal, keyed by stage, so each stage has something to act on.
STAGE_EMAILS = {
    "lead": (
        "Interested in Northpeak {plan}",
        "Hi Sam,\n\nWe're looking at analytics tools for our {industry} team. "
        "Could we book a 30-minute demo of the {plan} plan next week?\n\nThanks,\n{first}",
    ),
    "qualified": (
        "Follow-up questions after our call",
        "Hi Sam,\n\nThanks for the call. Two questions before we move on: does {plan} "
        "include SSO, and is there a seat limit?\n\nBest,\n{first}",
    ),
    "proposal": (
        "Re: Proposal for {deal}",
        "Hi Sam,\n\nWe reviewed the proposal. The team likes it, but the budget is tight. "
        "Is a 10% discount possible if we sign a two-year term?\n\n{first}",
    ),
    "negotiation": (
        "Contract redlines - {company}",
        "Hi Sam,\n\nLegal sent back redlines on the liability cap (section 9). "
        "Can your side review by Friday?\n\nRegards,\n{first}",
    ),
    "won": (
        "Signed: {deal}",
        "Hi Sam,\n\nAttached is the countersigned order form. Who should we talk to "
        "about onboarding?\n\nCheers,\n{first}",
    ),
    "lost": (
        "Decision on analytics vendor",
        "Hi Sam,\n\nThanks for your time. We've decided to go with another vendor for now. "
        "Happy to reconnect next year.\n\n{first}",
    ),
}

NOISE_THREADS = [
    ("billing@saas-tools.test", "Your invoice for November", "Your invoice #4471 for $129.00 is ready."),
    ("events@devconf.test", "Last chance: DevConf early-bird tickets", "Early-bird pricing ends Sunday."),
    ("priya@northpeak.test", "Q4 pipeline review moved to Thursday", "Hi team, the pipeline review is now Thursday 3pm."),
    ("jordan@northpeak.test", "Can you cover my Tuesday demo?", "I'm out Tuesday. Could you take the 11am demo?"),
    ("it@northpeak.test", "Password expires in 5 days", "Your Northpeak password expires in 5 days."),
    ("newsletter@analytics-weekly.test", "This week in analytics", "Top stories: warehouse costs, dbt tips, and more."),
]


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def seed_world(db: Session) -> None:
    fake = Faker()
    fake.seed_instance(SEED)
    rng = random.Random(SEED)

    def at(days: float, hours: float = 0) -> datetime:
        return BASE_TIME + timedelta(days=days, hours=hours)

    # Companies
    companies: list[Company] = []
    used_domains: set[str] = set()
    while len(companies) < N_COMPANIES:
        name = fake.company()
        domain = f"{_slug(name)}.test"
        if domain in used_domains:
            continue
        used_domains.add(domain)
        companies.append(
            Company(
                id=len(companies) + 1,
                name=name,
                domain=domain,
                industry=rng.choice(INDUSTRIES),
                employees=rng.choice([25, 60, 120, 300, 800, 2500]),
                created_at=at(-rng.randint(60, 400)),
            )
        )
    db.add_all(companies)
    db.flush()

    # Contacts: every company gets at least two
    contacts: list[Contact] = []
    used_emails: set[str] = set()
    for i in range(N_CONTACTS):
        company = companies[i % N_COMPANIES] if i < 2 * N_COMPANIES else rng.choice(companies)
        while True:
            first, last = fake.first_name(), fake.last_name()
            email = f"{first.lower()}.{last.lower()}@{company.domain}"
            if email not in used_emails:
                used_emails.add(email)
                break
        contacts.append(
            Contact(
                id=i + 1,
                company_id=company.id,
                first_name=first,
                last_name=last,
                email=email,
                phone=f"+1-555-{rng.randint(100, 999)}-{rng.randint(1000, 9999)}",
                title=fake.job()[:100],
                created_at=company.created_at + timedelta(days=rng.randint(1, 50)),
            )
        )
    db.add_all(contacts)
    db.flush()

    by_company: dict[int, list[Contact]] = {}
    for c in contacts:
        by_company.setdefault(c.company_id, []).append(c)

    # Deals: every stage is represented. Each company gets two deals; the second
    # round is shifted one stage so a company's deals never share a stage, and
    # owners rotate independently of stage so each stage has a mix of reps.
    deals: list[Deal] = []
    for i in range(N_DEALS):
        company = companies[i % N_COMPANIES]
        contact = rng.choice(by_company[company.id])
        plan = rng.choice(list(PLANS))
        stage = DEAL_STAGES[(i + i // N_COMPANIES) % len(DEAL_STAGES)]
        created = at(-rng.randint(10, 90))
        deals.append(
            Deal(
                id=i + 1,
                company_id=company.id,
                contact_id=contact.id,
                title=f"{company.name} - {plan}",
                amount=PLANS[plan] * rng.choice([1, 1, 2]),
                stage=stage,
                owner=REPS[(i // 4) % len(REPS)],
                close_date=(BASE_TIME + timedelta(days=rng.randint(-20, 60))).date(),
                created_at=created,
                updated_at=created + timedelta(days=rng.randint(1, 9)),
            )
        )
    db.add_all(deals)
    db.flush()

    # Notes and tasks on a subset of deals
    notes: list[Note] = []
    tasks: list[Task] = []
    for deal in deals[::2]:
        notes.append(
            Note(
                id=len(notes) + 1,
                deal_id=deal.id,
                contact_id=deal.contact_id,
                body=f"Discovery call. Main pain point: {fake.bs()}.",
                author=deal.owner,
                created_at=deal.created_at + timedelta(days=1),
            )
        )
    for deal in deals:
        if deal.stage in ("won", "lost"):
            continue
        tasks.append(
            Task(
                id=len(tasks) + 1,
                deal_id=deal.id,
                contact_id=deal.contact_id,
                title=f"Follow up with {next(c for c in contacts if c.id == deal.contact_id).first_name}",
                due_date=date(2026, 11, 2) + timedelta(days=rng.randint(-3, 14)),
                done=False,
                created_at=deal.updated_at,
            )
        )
    db.add_all(notes)
    db.add_all(tasks)
    db.flush()

    # Inbox: one deal thread per deal, then noise
    threads: list[Thread] = []
    emails: list[Email] = []
    company_by_id = {c.id: c for c in companies}
    contact_by_id = {c.id: c for c in contacts}

    def add_email(thread: Thread, direction: str, sender: str, to: list[str], body: str, ts: datetime, read: bool):
        emails.append(
            Email(
                id=len(emails) + 1,
                thread_id=thread.id,
                direction=direction,
                from_addr=sender,
                to_addrs=to,
                body=body,
                is_read=read,
                sent_at=ts,
            )
        )

    for deal in deals:
        contact = contact_by_id[deal.contact_id]
        company = company_by_id[deal.company_id]
        plan = deal.title.rsplit(" - ", 1)[1]
        fmt = dict(plan=plan, industry=company.industry.lower(), first=contact.first_name,
                   deal=deal.title, company=company.name)
        subject_t, body_t = STAGE_EMAILS[deal.stage]
        ts = at(-rng.randint(0, 6), rng.randint(0, 8))
        thread = Thread(
            id=len(threads) + 1,
            subject=subject_t.format(**fmt),
            contact_id=contact.id,
            deal_id=deal.id,
            folder="inbox",
            labels=[],
            updated_at=ts,
        )
        threads.append(thread)
        if deal.stage in ("proposal", "negotiation"):
            # Sam wrote first; the customer replied
            add_email(thread, "outbound", ME_EMAIL, [contact.email],
                      f"Hi {contact.first_name},\n\nSharing the {plan} proposal as discussed.\n\nSam",
                      ts - timedelta(days=2), True)
        add_email(thread, "inbound", contact.email, [ME_EMAIL], body_t.format(**fmt), ts,
                  read=deal.stage in ("won", "lost"))

    for sender, subject, body in NOISE_THREADS:
        ts = at(-rng.randint(0, 6), rng.randint(0, 8))
        thread = Thread(id=len(threads) + 1, subject=subject, contact_id=None, deal_id=None,
                        folder="inbox", labels=[], updated_at=ts)
        threads.append(thread)
        add_email(thread, "inbound", sender, [ME_EMAIL], body, ts, read=rng.random() < 0.5)

    db.add_all(threads)
    db.flush()
    db.add_all(emails)
    db.flush()  # parents above are flushed first: the models declare no relationships,
    # so SQLAlchemy cannot order inserts across tables by itself
    _reset_sequences(db)  # explicit ids above don't advance Postgres sequences
    db.commit()
