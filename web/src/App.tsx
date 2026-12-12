import { useEffect, useState } from "react";
import { api } from "./api";
import { CurrencySelect } from "./currency";
import { useLive } from "./live";
import Inbox from "./views/Inbox";
import Contacts from "./views/Contacts";
import Deals from "./views/Deals";
import Sandbox from "./views/Sandbox";

const VIEWS = {
  inbox: { label: "Inbox", Component: Inbox },
  contacts: { label: "Contacts", Component: Contacts },
  deals: { label: "Deals", Component: Deals },
  sandbox: { label: "Sandbox", Component: Sandbox },
} as const;
type ViewName = keyof typeof VIEWS;

function currentView(): ViewName {
  const v = window.location.hash.replace(/^#\/?/, "");
  return v in VIEWS ? (v as ViewName) : "inbox";
}

export default function App() {
  const [view, setView] = useState<ViewName>(currentView);
  const live = useLive();
  const [isDemo, setIsDemo] = useState(false);

  useEffect(() => {
    const onHash = () => setView(currentView());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    api.state().then((s) => setIsDemo(s.demo !== null), () => {});
  }, []);

  const { Component } = VIEWS[view];
  const summary = live.diff?.summary ?? {};
  const added = Object.values(summary).reduce((n, s) => n + s.added, 0);
  const changed = Object.values(summary).reduce((n, s) => n + s.changed, 0);
  const removed = Object.values(summary).reduce((n, s) => n + s.removed, 0);

  return (
    <div className="shell">
      <header className="topbar">
        <a className="brand" href="#/inbox">
          <span className="brand-mark" aria-hidden>◩</span>
          <span>Agent Eval <em>CRM</em></span>
        </a>
        {isDemo && (
          <a href="#/sandbox" className="demo-tag mono" title="Shared by every visitor and reset on a timer. See the Sandbox tab.">
            public demo
          </a>
        )}
        <nav className="tabs">
          {(Object.keys(VIEWS) as ViewName[]).map((name) => (
            <a key={name} href={`#/${name}`} className={name === view ? "tab active" : "tab"}>
              {VIEWS[name].label}
            </a>
          ))}
        </nav>
        <div className="topbar-right">
          <CurrencySelect />
          <a href="#/sandbox" className={live.total ? "meter dirty" : "meter"} title="Rows changed since the baseline snapshot">
          <span className="meter-dot" aria-hidden />
          <span className="meter-label">{live.total ? "changed vs baseline" : "at baseline"}</span>
          <span className="meter-counts mono">
            <span className="c-add">+{added}</span>
            <span className="c-chg">~{changed}</span>
            <span className="c-del">−{removed}</span>
          </span>
          </a>
        </div>
      </header>
      <main className="stage" key={view}>
        <Component />
      </main>
    </div>
  );
}
