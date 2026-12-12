"""MCP tools for agents. Each tool is a thin wrapper over `services`, so an agent
sees exactly the same data and rules as the REST API and the UI, and every write
is audited with source "mcp".

Sandbox controls (snapshot, reset, diff) are deliberately NOT exposed here: the
agent under test must not be able to reset or inspect its own grading.
"""

import os
from collections.abc import Callable
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from . import services
from .db import session_scope
from .seed import ME_EMAIL, ME_NAME

SOURCE = "mcp"

Stage = Literal["lead", "qualified", "proposal", "negotiation", "won", "lost"]
Folder = Literal["inbox", "archive", "trash"]
ListFolder = Literal["inbox", "archive", "trash", "sent", "all"]

INSTRUCTIONS = f"""\
You are working inside the CRM and email inbox of {ME_NAME} <{ME_EMAIL}>, an account
executive at Northpeak, a fictional analytics vendor. The CRM holds companies,
contacts, deals (stages: lead, qualified, proposal, negotiation, won, lost), notes and
tasks. The inbox holds email threads; most are linked to a contact and a deal.

Tips: look things up before changing them (search_contacts, list_threads, get_deal).
Ids are integers and stable. Dates are YYYY-MM-DD. Every change you make is recorded.
"""


def _run(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Open a session, call a service, and turn domain errors into ToolError so the
    agent sees the real reason (any other exception reaches it only as a generic
    "Error executing tool")."""
    with session_scope() as db:
        try:
            return fn(db, *args, **kwargs)
        except (services.NotFound, services.Invalid) as e:
            raise ToolError(str(e)) from e


def _given(**kwargs: Any) -> dict[str, Any]:
    return {k: v for k, v in kwargs.items() if v is not None}


def _transport_security() -> TransportSecuritySettings | None:
    """MCP_ALLOWED_HOSTS="localhost:*,api:*" allows those Host headers (needed behind
    Docker/nginx). Render's public hostname (RENDER_EXTERNAL_HOSTNAME, set by Render)
    is added automatically. Neither set: the SDK default, which only accepts localhost."""
    raw = os.environ.get("MCP_ALLOWED_HOSTS", "")
    hosts = [h.strip() for h in raw.split(",") if h.strip()]
    if render_host := os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip():
        hosts.append(render_host)
    if not hosts:
        return None
    return TransportSecuritySettings(
        allowed_hosts=hosts,
        allowed_origins=[f"http://{h}" for h in hosts] + [f"https://{h}" for h in hosts],
    )


def build_mcp() -> MCPServer:
    """A fresh server per app: the SDK's session manager can only run once."""
    mcp = MCPServer(name="Agent Eval CRM", instructions=INSTRUCTIONS)

    # ------------------------------------------------------------ companies

    @mcp.tool()
    def list_companies(query: str | None = None) -> list[dict[str, Any]]:
        """List customer companies, optionally filtered by a substring of the name or domain."""
        return _run(services.list_companies, q=query)

    @mcp.tool()
    def get_company(company_id: int) -> dict[str, Any]:
        """Get one company with all its contacts and deals."""
        return _run(services.get_company, company_id)

    # ------------------------------------------------------------ contacts

    @mcp.tool()
    def search_contacts(query: str | None = None, company_id: int | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """Find contacts by first/last/full name, email, or company name (case-insensitive
        substring). Optionally restrict to one company."""
        return _run(services.search_contacts, q=query, company_id=company_id, limit=limit)

    @mcp.tool()
    def get_contact(contact_id: int) -> dict[str, Any]:
        """Get one contact with their company, deals, notes, tasks and email threads."""
        return _run(services.get_contact, contact_id)

    @mcp.tool()
    def create_contact(first_name: str, last_name: str, email: str, company_id: int | None = None,
                       phone: str | None = None, title: str | None = None) -> dict[str, Any]:
        """Create a contact. Email must be unique."""
        data = _given(first_name=first_name, last_name=last_name, email=email,
                      company_id=company_id, phone=phone, title=title)
        return _run(services.create_contact, SOURCE, data)

    @mcp.tool()
    def update_contact(contact_id: int, first_name: str | None = None, last_name: str | None = None,
                       email: str | None = None, phone: str | None = None, title: str | None = None,
                       company_id: int | None = None) -> dict[str, Any]:
        """Change a contact. Only the fields you pass are changed."""
        fields = _given(first_name=first_name, last_name=last_name, email=email,
                        phone=phone, title=title, company_id=company_id)
        return _run(services.update_contact, SOURCE, contact_id, fields)

    # ------------------------------------------------------------ deals

    @mcp.tool()
    def list_deals(stage: Stage | None = None, company_id: int | None = None, owner: str | None = None) -> list[dict[str, Any]]:
        """List deals, optionally filtered by stage, company or owner (rep's full name)."""
        return _run(services.list_deals, stage=stage, company_id=company_id, owner=owner)

    @mcp.tool()
    def get_deal(deal_id: int) -> dict[str, Any]:
        """Get one deal with its company, primary contact, notes, tasks and email threads."""
        return _run(services.get_deal, deal_id)

    @mcp.tool()
    def create_deal(title: str, company_id: int, amount: int = 0, stage: Stage = "lead",
                    contact_id: int | None = None, close_date: str | None = None,
                    owner: str = ME_NAME) -> dict[str, Any]:
        """Create a deal. amount is in whole dollars; close_date is YYYY-MM-DD."""
        data = _given(title=title, company_id=company_id, amount=amount, stage=stage,
                      contact_id=contact_id, close_date=close_date, owner=owner)
        return _run(services.create_deal, SOURCE, data)

    @mcp.tool()
    def update_deal(deal_id: int, stage: Stage | None = None, amount: int | None = None,
                    title: str | None = None, close_date: str | None = None,
                    owner: str | None = None, contact_id: int | None = None) -> dict[str, Any]:
        """Change a deal, e.g. move it to another stage or change the amount.
        Only the fields you pass are changed. amount is whole dollars; close_date is YYYY-MM-DD."""
        fields = _given(stage=stage, amount=amount, title=title, close_date=close_date,
                        owner=owner, contact_id=contact_id)
        return _run(services.update_deal, SOURCE, deal_id, fields)

    # ------------------------------------------------------------ notes & tasks

    @mcp.tool()
    def add_note(body: str, deal_id: int | None = None, contact_id: int | None = None) -> dict[str, Any]:
        """Add a note to a deal and/or a contact (at least one is required). Authored by Sam Rivera."""
        return _run(services.add_note, SOURCE, body, deal_id=deal_id, contact_id=contact_id)

    @mcp.tool()
    def list_tasks(done: bool | None = None, deal_id: int | None = None) -> list[dict[str, Any]]:
        """List tasks ordered by due date. done=false for open tasks only."""
        return _run(services.list_tasks, done=done, deal_id=deal_id)

    @mcp.tool()
    def create_task(title: str, due_date: str | None = None, deal_id: int | None = None,
                    contact_id: int | None = None) -> dict[str, Any]:
        """Create a to-do, optionally linked to a deal or contact. due_date is YYYY-MM-DD."""
        return _run(services.create_task, SOURCE, title, due_date=due_date,
                    deal_id=deal_id, contact_id=contact_id)

    @mcp.tool()
    def complete_task(task_id: int) -> dict[str, Any]:
        """Mark a task as done."""
        return _run(services.complete_task, SOURCE, task_id)

    # ------------------------------------------------------------ inbox

    @mcp.tool()
    def list_threads(folder: ListFolder = "inbox", query: str | None = None, unread_only: bool = False,
                     label: str | None = None, deal_id: int | None = None, contact_id: int | None = None,
                     limit: int = 50) -> list[dict[str, Any]]:
        """List email threads, newest first, with a snippet of the latest message.
        folder: inbox, archive, trash, sent (threads Sam wrote in) or all.
        query matches subject, body or sender address."""
        return _run(services.list_threads, folder=None if folder == "all" else folder, q=query,
                    unread_only=unread_only, label=label, deal_id=deal_id, contact_id=contact_id, limit=limit)

    @mcp.tool()
    def get_thread(thread_id: int) -> dict[str, Any]:
        """Read every email in a thread, oldest first. Does not mark it read."""
        return _run(services.get_thread, thread_id)

    @mcp.tool()
    def send_email(to: list[str], subject: str, body: str, deal_id: int | None = None) -> dict[str, Any]:
        """Start a new thread by sending an email from Sam. Use reply_to_thread to answer an existing one."""
        return _run(services.send_email, SOURCE, to, subject, body, deal_id=deal_id)

    @mcp.tool()
    def reply_to_thread(thread_id: int, body: str) -> dict[str, Any]:
        """Reply in an existing thread. Goes to the last person who wrote to Sam in it."""
        return _run(services.reply, SOURCE, thread_id, body)

    @mcp.tool()
    def mark_thread_read(thread_id: int, read: bool = True) -> dict[str, Any]:
        """Mark every email in a thread read (or unread with read=false)."""
        return _run(services.mark_thread_read, SOURCE, thread_id, read)

    @mcp.tool()
    def move_thread(thread_id: int, folder: Folder) -> dict[str, Any]:
        """Move a thread to inbox, archive or trash."""
        return _run(services.move_thread, SOURCE, thread_id, folder)

    @mcp.tool()
    def set_thread_labels(thread_id: int, add: list[str] | None = None, remove: list[str] | None = None) -> dict[str, Any]:
        """Add and/or remove free-text labels on a thread (e.g. "urgent", "follow-up")."""
        return _run(services.set_labels, SOURCE, thread_id, add=add, remove=remove)

    return mcp


def mcp_http_app(mcp: MCPServer):
    return mcp.streamable_http_app(streamable_http_path="/mcp", transport_security=_transport_security())
