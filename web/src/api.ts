// Typed client for the Agent Eval CRM REST API. Same-origin: Vite proxies /api in dev,
// nginx proxies it in Docker.

export type Stage = "lead" | "qualified" | "proposal" | "negotiation" | "won" | "lost";
export type Folder = "inbox" | "archive" | "trash" | "sent" | "all";

export interface Company {
  id: number;
  name: string;
  domain: string;
  industry: string;
  employees: number;
}

export interface Contact {
  id: number;
  company_id: number | null;
  first_name: string;
  last_name: string;
  email: string;
  phone: string | null;
  title: string | null;
  company_name?: string | null;
}

export interface Deal {
  id: number;
  company_id: number;
  contact_id: number | null;
  title: string;
  amount: number;
  stage: Stage;
  owner: string;
  close_date: string | null;
  updated_at: string;
  company_name?: string;
}

export interface Note {
  id: number;
  deal_id: number | null;
  contact_id: number | null;
  body: string;
  author: string;
  created_at: string;
}

export interface Task {
  id: number;
  title: string;
  due_date: string | null;
  done: boolean;
  deal_id: number | null;
}

export interface Thread {
  id: number;
  subject: string;
  contact_id: number | null;
  deal_id: number | null;
  folder: string;
  labels: string[];
  updated_at: string;
  message_count: number;
  unread_count: number;
  last_from: string | null;
  snippet: string;
}

export interface Email {
  id: number;
  direction: "inbound" | "outbound";
  from_addr: string;
  to_addrs: string[];
  body: string;
  is_read: boolean;
  sent_at: string;
}

export interface ThreadDetail extends Omit<Thread, "message_count" | "unread_count" | "last_from" | "snippet"> {
  emails: Email[];
}

export interface ContactDetail extends Contact {
  company: Company | null;
  deals: Deal[];
  notes: Note[];
  tasks: Task[];
  threads: Thread[];
}

export interface FieldChange {
  before: unknown;
  after: unknown;
}

export interface TableDiff {
  added: Record<string, unknown>[];
  removed: Record<string, unknown>[];
  changed: { id: number; fields: Record<string, FieldChange> }[];
}

export interface DiffResponse {
  against: string;
  ignored_fields: string[];
  summary: Record<string, { added: number; removed: number; changed: number }>;
  diff: Record<string, TableDiff>;
}

export interface SnapshotInfo {
  name: string;
  created_at: string;
  counts: Record<string, number>;
}

export interface AuditEntry {
  id: number;
  ts: string;
  source: "rest" | "mcp" | "seed";
  action: string;
  entity: string;
  entity_id: number | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
}

/** Present only on the hosted demo (DEMO_MODE=1). */
export interface DemoInfo {
  reset_minutes: number;
  next_reset_at: string | null;
  max_writes: number;
}

export interface SandboxState {
  counts: Record<string, number>;
  snapshots: SnapshotInfo[];
  audit_entries: number;
  demo: DemoInfo | null;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = res.headers.get("content-type")?.includes("json") ? await res.json() : null;
  if (!res.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : res.statusText;
    throw new ApiError(res.status, detail);
  }
  return data as T;
}

function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

export const api = {
  threads: (p: { folder?: Folder; q?: string; unread_only?: boolean; label?: string }) =>
    request<Thread[]>("GET", `/api/threads${qs(p)}`),
  thread: (id: number) => request<ThreadDetail>("GET", `/api/threads/${id}`),
  reply: (id: number, body: string) => request<ThreadDetail>("POST", `/api/threads/${id}/reply`, { body }),
  markRead: (id: number, read: boolean) => request<ThreadDetail>("POST", `/api/threads/${id}/read`, { read }),
  move: (id: number, folder: string) => request<Thread>("POST", `/api/threads/${id}/move`, { folder }),
  labels: (id: number, add: string[], remove: string[]) =>
    request<Thread>("POST", `/api/threads/${id}/labels`, { add, remove }),

  contacts: (q?: string) => request<Contact[]>("GET", `/api/contacts${qs({ q, limit: 200 })}`),
  contact: (id: number) => request<ContactDetail>("GET", `/api/contacts/${id}`),
  addNote: (body: string, ids: { deal_id?: number | null; contact_id?: number | null }) =>
    request<Note>("POST", "/api/notes", { body, ...ids }),

  deals: () => request<Deal[]>("GET", "/api/deals"),
  updateDeal: (id: number, fields: Partial<Pick<Deal, "stage" | "amount" | "title">>) =>
    request<Deal>("PATCH", `/api/deals/${id}`, fields),

  diff: (against = "baseline", ignore = "updated_at") =>
    request<DiffResponse>("GET", `/api/sandbox/diff${qs({ against, ignore })}`),
  state: () => request<SandboxState>("GET", "/api/sandbox/state"),
  snapshots: () => request<SnapshotInfo[]>("GET", "/api/sandbox/snapshots"),
  saveSnapshot: (name: string) => request<SnapshotInfo>("POST", "/api/sandbox/snapshots", { name }),
  reset: (snapshot: string) => request<unknown>("POST", `/api/sandbox/reset${qs({ snapshot })}`),
  audit: (source?: string) => request<AuditEntry[]>("GET", `/api/sandbox/audit${qs({ source, limit: 200 })}`),
};
