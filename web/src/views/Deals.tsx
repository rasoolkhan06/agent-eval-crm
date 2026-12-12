import { useState } from "react";
import { api, type Deal, type Stage } from "../api";
import { useCurrency } from "../currency";
import { fmtDate } from "../format";
import { useLive, useLiveQuery } from "../live";

const STAGES: Stage[] = ["lead", "qualified", "proposal", "negotiation", "won", "lost"];

export default function Deals() {
  const live = useLive();
  const { money, stored } = useCurrency();
  const { data: deals, error } = useLiveQuery(() => api.deals());
  const [dragging, setDragging] = useState<number | null>(null);
  const [over, setOver] = useState<Stage | null>(null);
  const [owner, setOwner] = useState("all");
  const [moveError, setMoveError] = useState<string | null>(null);

  async function move(deal: Deal, stage: Stage) {
    if (deal.stage === stage) return;
    setMoveError(null);
    try {
      await api.updateDeal(deal.id, { stage });
      live.refresh();
    } catch (e) {
      setMoveError((e as Error).message);
    }
  }

  if (error) return <p className="error pad">{error}</p>;
  if (!deals) return <p className="empty pad">Loading…</p>;

  const owners = [...new Set(deals.map((d) => d.owner))].sort();
  const shown = owner === "all" ? deals : deals.filter((d) => d.owner === owner);
  const open = shown.filter((d) => d.stage !== "won" && d.stage !== "lost");

  return (
    <div className="deals">
      <div className="deals-bar">
        <h1>Pipeline</h1>
        <div className="stat"><span className="mono">{money(open.reduce((n, d) => n + d.amount, 0))}</span> open</div>
        <div className="stat"><span className="mono">{open.length}</span> open deals</div>
        <select value={owner} onChange={(e) => setOwner(e.target.value)} aria-label="Filter by owner">
          <option value="all">All owners</option>
          {owners.map((o) => <option key={o}>{o}</option>)}
        </select>
        {moveError && <span className="error">{moveError}</span>}
      </div>
      <div className="board">
        {STAGES.map((stage) => {
          const cards = shown.filter((d) => d.stage === stage);
          return (
            <section key={stage}
                     className={["column", `stage-${stage}`, over === stage ? "over" : ""].join(" ")}
                     onDragOver={(e) => { e.preventDefault(); setOver(stage); }}
                     onDragLeave={() => setOver((s) => (s === stage ? null : s))}
                     onDrop={() => {
                       const deal = deals.find((d) => d.id === dragging);
                       if (deal) move(deal, stage);
                       setDragging(null);
                       setOver(null);
                     }}>
              <header className="column-head">
                <span className="stage-name">{stage}</span>
                <span className="mono">{cards.length} · {money(cards.reduce((n, d) => n + d.amount, 0))}</span>
              </header>
              {cards.map((d) => (
                <article key={d.id} draggable
                         onDragStart={() => setDragging(d.id)}
                         onDragEnd={() => { setDragging(null); setOver(null); }}
                         className={["card", dragging === d.id ? "dragging" : "", live.touched("deals", d.id) ? "touched" : ""].join(" ")}>
                  <div className="card-company">{d.company_name}</div>
                  <div className="card-title">{d.title.split(" - ").pop()} plan</div>
                  <div className="card-foot">
                    <span className="mono amount" title={stored(d.amount)}>{money(d.amount)}</span>
                    <span className="mono">close {fmtDate(d.close_date)}</span>
                  </div>
                  <div className="card-foot">
                    <span className="owner">{d.owner}</span>
                    <select className="stage-select" value={d.stage} aria-label={`Stage of deal ${d.id}`}
                            onChange={(e) => move(d, e.target.value as Stage)}>
                      {STAGES.map((s) => <option key={s}>{s}</option>)}
                    </select>
                  </div>
                  <span className="card-id mono">#{d.id}</span>
                </article>
              ))}
            </section>
          );
        })}
      </div>
    </div>
  );
}
