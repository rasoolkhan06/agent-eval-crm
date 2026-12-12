import { useEffect, useState } from "react";
import { api, type Folder, type ThreadDetail } from "../api";
import { fmtDate, fmtDateTime, nameFromEmail } from "../format";
import { useLive, useLiveQuery } from "../live";

const FOLDERS: { id: Folder; label: string }[] = [
  { id: "inbox", label: "Inbox" },
  { id: "sent", label: "Sent" },
  { id: "archive", label: "Archive" },
  { id: "trash", label: "Trash" },
  { id: "all", label: "All mail" },
];

export default function Inbox() {
  const live = useLive();
  const [folder, setFolder] = useState<Folder>("inbox");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [selected, setSelected] = useState<number | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setQuery(q), 250);
    return () => clearTimeout(t);
  }, [q]);

  const { data: threads, error } = useLiveQuery(
    () => api.threads({ folder, q: query, unread_only: unreadOnly }),
    [folder, query, unreadOnly],
  );

  return (
    <div className="inbox">
      <aside className="rail">
        {FOLDERS.map((f) => (
          <button key={f.id} className={f.id === folder ? "rail-item active" : "rail-item"}
                  onClick={() => { setFolder(f.id); setSelected(null); }}>
            {f.label}
          </button>
        ))}
        <label className="check">
          <input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} />
          Unread only
        </label>
      </aside>

      <section className="list-pane">
        <div className="search">
          <input placeholder="Search subject, body, sender" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        {error && <p className="error">{error}</p>}
        {threads && threads.length === 0 && <p className="empty">Nothing in {folder}.</p>}
        <ul className="thread-list">
          {threads?.map((t, i) => {
            const touched = live.touched("threads", t.id) || live.threadHasNewEmail(t.id);
            return (
              <li key={t.id} style={{ animationDelay: `${Math.min(i, 12) * 18}ms` }}
                  className={[
                    "thread-row",
                    t.unread_count ? "unread" : "",
                    t.id === selected ? "selected" : "",
                    touched ? "touched" : "",
                  ].join(" ")}
                  onClick={() => setSelected(t.id)}>
                <div className="thread-top">
                  <span className="who">{nameFromEmail(t.last_from)}</span>
                  <span className="when mono">{fmtDate(t.updated_at)}</span>
                </div>
                <div className="subject">
                  {t.subject}
                  {t.message_count > 1 && <span className="count mono">{t.message_count}</span>}
                </div>
                <div className="snippet">{t.snippet.replace(/^Hi \w+,\s*/, "")}</div>
                {t.labels.length > 0 && (
                  <div className="labels">{t.labels.map((l) => <span key={l} className="label">{l}</span>)}</div>
                )}
              </li>
            );
          })}
        </ul>
      </section>

      <section className="read-pane">
        {selected ? <ThreadView id={selected} onGone={() => setSelected(null)} /> : (
          <div className="placeholder">
            <p className="kicker">Inbox of Sam Rivera</p>
            <p>Select a thread. Reading does not mark it read, so browsing never shows up in the diff.</p>
          </div>
        )}
      </section>
    </div>
  );
}

function ThreadView({ id, onGone }: { id: number; onGone: () => void }) {
  const live = useLive();
  const { data: thread, error } = useLiveQuery(() => api.thread(id), [id]);
  const [reply, setReply] = useState("");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => { setReply(""); setActionError(null); }, [id]);

  async function act(fn: () => Promise<unknown>, after?: () => void) {
    setBusy(true);
    setActionError(null);
    try {
      await fn();
      after?.();
      live.refresh();
    } catch (e) {
      setActionError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (error) return <p className="error">{error}</p>;
  if (!thread) return <div className="placeholder"><p>Loading…</p></div>;

  const unread = thread.emails.some((e) => !e.is_read);
  return (
    <article className="thread">
      <header className="thread-head">
        <h2>{thread.subject}</h2>
        <div className="meta mono">
          #{thread.id} · {thread.folder}
          {thread.deal_id && <> · <a href="#/deals">deal {thread.deal_id}</a></>}
        </div>
        <div className="actions">
          <button disabled={busy} onClick={() => act(() => api.markRead(id, unread))}>
            Mark {unread ? "read" : "unread"}
          </button>
          {thread.folder !== "archive" && <button disabled={busy} onClick={() => act(() => api.move(id, "archive"), onGone)}>Archive</button>}
          {thread.folder !== "trash" && <button disabled={busy} onClick={() => act(() => api.move(id, "trash"), onGone)}>Trash</button>}
          {thread.folder !== "inbox" && <button disabled={busy} onClick={() => act(() => api.move(id, "inbox"), onGone)}>Move to inbox</button>}
          <form className="label-form" onSubmit={(e) => {
            e.preventDefault();
            if (label.trim()) act(() => api.labels(id, [label.trim()], []), () => setLabel(""));
          }}>
            <input placeholder="+ label" value={label} onChange={(e) => setLabel(e.target.value)} />
          </form>
        </div>
        {thread.labels.length > 0 && (
          <div className="labels">
            {thread.labels.map((l) => (
              <button key={l} className="label removable" title="Remove label"
                      onClick={() => act(() => api.labels(id, [], [l]))}>{l} ×</button>
            ))}
          </div>
        )}
      </header>

      <Emails thread={thread} />

      <form className="reply" onSubmit={(e) => {
        e.preventDefault();
        if (reply.trim()) act(() => api.reply(id, reply), () => setReply(""));
      }}>
        <textarea placeholder="Reply as Sam…" rows={4} value={reply} onChange={(e) => setReply(e.target.value)} />
        <div className="reply-bar">
          {actionError && <span className="error">{actionError}</span>}
          <button className="primary" disabled={busy || !reply.trim()}>Send reply</button>
        </div>
      </form>
    </article>
  );
}

function Emails({ thread }: { thread: ThreadDetail }) {
  const live = useLive();
  return (
    <ol className="emails">
      {thread.emails.map((e) => (
        <li key={e.id} className={[
          "email", e.direction, e.is_read ? "" : "unread", live.touched("emails", e.id) ? "touched" : "",
        ].join(" ")}>
          <div className="email-head">
            <span className="who">{e.direction === "outbound" ? "Sam Rivera" : nameFromEmail(e.from_addr)}</span>
            <span className="addr mono">{e.direction === "outbound" ? `to ${e.to_addrs.join(", ")}` : e.from_addr}</span>
            <span className="when mono">{fmtDateTime(e.sent_at)}</span>
          </div>
          <p className="body">{e.body}</p>
        </li>
      ))}
    </ol>
  );
}
