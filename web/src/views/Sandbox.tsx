import { useState } from "react";
import { api, type TableDiff } from "../api";
import { fmtDateTime, fmtTime, fmtValue } from "../format";
import { useLive, useLiveQuery } from "../live";

// Fields worth showing for an added/removed row, per table.
const HEADLINE: Record<string, string[]> = {
  companies: ["name", "domain"],
  contacts: ["first_name", "last_name", "email"],
  deals: ["title", "stage", "amount"],
  notes: ["body", "deal_id", "contact_id"],
  tasks: ["title", "due_date", "deal_id"],
  threads: ["subject", "folder"],
  emails: ["thread_id", "direction", "to_addrs", "body"],
};

export default function Sandbox() {
  const live = useLive();
  const [against, setAgainst] = useState("baseline");
  const [ignoreUpdated, setIgnoreUpdated] = useState(true);
  const [source, setSource] = useState("");
  const [name, setName] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const { data: diff } = useLiveQuery(() => api.diff(against, ignoreUpdated ? "updated_at" : ""), [against, ignoreUpdated]);
  const { data: snapshots } = useLiveQuery(() => api.snapshots(), [message]);
  const { data: audit } = useLiveQuery(() => api.audit(source || undefined), [source]);
  const { data: state } = useLiveQuery(() => api.state(), [message]);
  const demo = state?.demo;

  async function run(fn: () => Promise<unknown>, ok: string) {
    try {
      await fn();
      setMessage({ ok: true, text: ok });
      live.refresh();
    } catch (e) {
      setMessage({ ok: false, text: (e as Error).message });
    }
  }

  const tables = Object.entries(diff?.diff ?? {});
  const mcpUrl = `${window.location.origin}/mcp`;

  return (
    <div className="sandbox">
      <section className="diff-pane">
        <div className="pane-head">
          <h1>Diff</h1>
          <label>against
            <select value={against} onChange={(e) => setAgainst(e.target.value)}>
              {snapshots?.map((s) => <option key={s.name}>{s.name}</option>)}
            </select>
          </label>
          <label className="check">
            <input type="checkbox" checked={ignoreUpdated} onChange={(e) => setIgnoreUpdated(e.target.checked)} />
            ignore updated_at
          </label>
        </div>
        {diff && tables.length === 0 && (
          <div className="clean">
            <span className="clean-mark mono">0</span>
            <p>No changes since <b>{against}</b>. Point an agent at the MCP endpoint and watch this page.</p>
          </div>
        )}
        {tables.map(([table, d]) => <TableBlock key={table} table={table} d={d} />)}
      </section>

      <aside className="side">
        <section className="box">
          <h2>Connect an agent</h2>
          <p className="muted">Streamable HTTP MCP endpoint. Sandbox controls are not exposed to the agent.</p>
          <code className="endpoint mono">{mcpUrl}</code>
          {demo && (
            <p className="demo-note">
              <b>Public demo.</b> Every visitor shares this world. It resets to the baseline every{" "}
              {demo.reset_minutes} min
              {demo.next_reset_at && (
                <> (next at {fmtTime(demo.next_reset_at)})</>
              )}{" "}
              and whenever the server sleeps. To grade an agent in private, run it locally.
            </p>
          )}
        </section>

        <section className="box">
          <h2>Snapshots</h2>
          <ul className="snapshots">
            {snapshots?.map((s) => (
              <li key={s.name}>
                <div>
                  <span className="mono snap-name">{s.name}</span>
                  <span className="muted mono">{fmtDateTime(s.created_at)}</span>
                </div>
                <div className="snap-actions">
                  <button onClick={() => setAgainst(s.name)} disabled={against === s.name}>Diff</button>
                  <button className="danger" onClick={() => {
                    if (window.confirm(`Reset the whole world to "${s.name}"? This discards every change and clears the audit log.`)) {
                      run(() => api.reset(s.name), `Reset to ${s.name}.`);
                    }
                  }}>Reset</button>
                </div>
              </li>
            ))}
          </ul>
          <form className="snap-form" onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) run(() => api.saveSnapshot(name.trim()), `Saved snapshot ${name.trim()}.`).then(() => setName(""));
          }}>
            <input placeholder="snapshot-name" value={name} onChange={(e) => setName(e.target.value)} />
            <button disabled={!name.trim()}>Save current</button>
          </form>
          {message && <p className={message.ok ? "ok" : "error"}>{message.text}</p>}
        </section>

        <section className="box audit-box">
          <div className="pane-head">
            <h2>Audit log</h2>
            <select value={source} onChange={(e) => setSource(e.target.value)} aria-label="Filter by source">
              <option value="">all sources</option>
              <option value="mcp">mcp</option>
              <option value="rest">rest</option>
            </select>
          </div>
          {audit?.length === 0 && <p className="empty">No writes yet.</p>}
          <ol className="audit">
            {audit?.map((a) => (
              <li key={a.id}>
                <span className={`src src-${a.source} mono`}>{a.source}</span>
                <span className="mono">{a.action}</span>
                <span className="muted mono">{a.entity} #{a.entity_id}</span>
                <span className="muted mono when">{fmtDateTime(a.ts)}</span>
              </li>
            ))}
          </ol>
        </section>
      </aside>
    </div>
  );
}

function TableBlock({ table, d }: { table: string; d: TableDiff }) {
  const fields = HEADLINE[table] ?? [];
  return (
    <section className="table-block">
      <h3>
        <span className="mono">{table}</span>
        {d.added.length > 0 && <span className="c-add mono">+{d.added.length}</span>}
        {d.changed.length > 0 && <span className="c-chg mono">~{d.changed.length}</span>}
        {d.removed.length > 0 && <span className="c-del mono">−{d.removed.length}</span>}
      </h3>
      <ul className="diff-rows">
        {d.changed.map((c) => (
          <li key={`c${c.id}`} className="row-chg">
            <span className="row-id mono">~ #{c.id}</span>
            <div className="fields">
              {Object.entries(c.fields).map(([f, v]) => (
                <div key={f} className="field mono">
                  <span className="fname">{f}</span>
                  <span className="before">{fmtValue(v.before)}</span>
                  <span className="arrow">→</span>
                  <span className="after">{fmtValue(v.after)}</span>
                </div>
              ))}
            </div>
          </li>
        ))}
        {d.added.map((r) => (
          <li key={`a${r.id}`} className="row-add">
            <span className="row-id mono">+ #{String(r.id)}</span>
            <div className="fields">
              {fields.map((f) => (
                <div key={f} className="field mono"><span className="fname">{f}</span><span>{fmtValue(r[f])}</span></div>
              ))}
            </div>
          </li>
        ))}
        {d.removed.map((r) => (
          <li key={`r${r.id}`} className="row-del">
            <span className="row-id mono">− #{String(r.id)}</span>
            <div className="fields">
              {fields.map((f) => (
                <div key={f} className="field mono"><span className="fname">{f}</span><span>{fmtValue(r[f])}</span></div>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
