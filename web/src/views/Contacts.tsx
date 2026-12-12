import { useEffect, useState } from "react";
import { api } from "../api";
import { useCurrency } from "../currency";
import { fmtDate } from "../format";
import { useLive, useLiveQuery } from "../live";

export default function Contacts() {
  const live = useLive();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<number | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setQuery(q), 200);
    return () => clearTimeout(t);
  }, [q]);

  const { data: contacts, error } = useLiveQuery(() => api.contacts(query), [query]);

  return (
    <div className="contacts">
      <section className="contact-list">
        <div className="search">
          <input placeholder="Search name, email, company" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        {error && <p className="error">{error}</p>}
        <table>
          <thead>
            <tr><th>Name</th><th>Company</th><th>Title</th></tr>
          </thead>
          <tbody>
            {contacts?.map((c) => (
              <tr key={c.id} onClick={() => setSelected(c.id)}
                  className={[c.id === selected ? "selected" : "", live.touched("contacts", c.id) ? "touched" : ""].join(" ")}>
                <td>
                  <div className="who">{c.first_name} {c.last_name}</div>
                  <div className="addr mono">{c.email}</div>
                </td>
                <td>{c.company_name ?? "—"}</td>
                <td className="muted">{c.title ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {contacts?.length === 0 && <p className="empty">No contacts match “{query}”.</p>}
      </section>
      <section className="contact-detail">
        {selected ? <ContactView id={selected} /> : (
          <div className="placeholder"><p>Select a contact to see their deals, notes, tasks and email.</p></div>
        )}
      </section>
    </div>
  );
}

function ContactView({ id }: { id: number }) {
  const live = useLive();
  const { money, stored } = useCurrency();
  const { data: c, error } = useLiveQuery(() => api.contact(id), [id]);
  const [note, setNote] = useState("");
  const [noteError, setNoteError] = useState<string | null>(null);

  if (error) return <p className="error">{error}</p>;
  if (!c) return <div className="placeholder"><p>Loading…</p></div>;

  async function addNote() {
    setNoteError(null);
    try {
      await api.addNote(note, { contact_id: id, deal_id: c!.deals[0]?.id ?? null });
      setNote("");
      live.refresh();
    } catch (e) {
      setNoteError((e as Error).message);
    }
  }

  return (
    <article className="profile">
      <header>
        <p className="kicker">{c.company?.name ?? "No company"} · {c.company?.industry}</p>
        <h2>{c.first_name} {c.last_name}</h2>
        <p className="muted">{c.title}</p>
        <dl className="facts mono">
          <dt>email</dt><dd>{c.email}</dd>
          <dt>phone</dt><dd>{c.phone ?? "—"}</dd>
          <dt>id</dt><dd>#{c.id}</dd>
        </dl>
      </header>

      <h3>Deals</h3>
      {c.deals.length === 0 && <p className="empty">None.</p>}
      <ul className="mini">
        {c.deals.map((d) => (
          <li key={d.id} className={live.touched("deals", d.id) ? "touched" : ""}>
            <span>{d.title}</span>
            <span className={`pill stage-${d.stage}`}>{d.stage}</span>
            <span className="mono" title={stored(d.amount)}>{money(d.amount)}</span>
          </li>
        ))}
      </ul>

      <h3>Email</h3>
      {c.threads.length === 0 && <p className="empty">None.</p>}
      <ul className="mini">
        {c.threads.map((t) => (
          <li key={t.id}><a href="#/inbox">{t.subject}</a><span className="mono">{fmtDate(t.updated_at)}</span></li>
        ))}
      </ul>

      <h3>Tasks</h3>
      {c.tasks.length === 0 && <p className="empty">None.</p>}
      <ul className="mini">
        {c.tasks.map((t) => (
          <li key={t.id} className={t.done ? "done" : ""}>
            <span>{t.done ? "✓ " : ""}{t.title}</span><span className="mono">due {fmtDate(t.due_date)}</span>
          </li>
        ))}
      </ul>

      <h3>Notes</h3>
      <ul className="notes">
        {c.notes.map((n) => (
          <li key={n.id} className={live.touched("notes", n.id) ? "touched" : ""}>
            <p>{n.body}</p>
            <span className="muted mono">{n.author} · {fmtDate(n.created_at)}</span>
          </li>
        ))}
      </ul>
      <form className="note-form" onSubmit={(e) => { e.preventDefault(); if (note.trim()) addNote(); }}>
        <textarea rows={3} placeholder="Add a note…" value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="reply-bar">
          {noteError && <span className="error">{noteError}</span>}
          <button className="primary" disabled={!note.trim()}>Add note</button>
        </div>
      </form>
    </article>
  );
}
