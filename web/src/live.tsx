// Live sync with the sandbox. Polls the diff against the baseline so that changes made
// by an agent over MCP show up in the UI without a reload: views refetch when the diff
// changes, and changed rows are marked.

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, type DiffResponse } from "./api";

const POLL_MS = 2500;

interface Live {
  /** Bumps whenever the world changes; use it as an effect dependency to refetch. */
  version: number;
  diff: DiffResponse | null;
  /** Total rows added + removed + changed since the baseline. */
  total: number;
  /** Ids added or changed since the baseline, per table. */
  touched: (table: string, id: number) => boolean;
  /** Thread ids with an email added since the baseline. */
  threadHasNewEmail: (id: number) => boolean;
  refresh: () => void;
}

const LiveContext = createContext<Live | null>(null);

export function LiveProvider({ children }: { children: ReactNode }) {
  const [diff, setDiff] = useState<DiffResponse | null>(null);
  const [version, setVersion] = useState(0);
  const signature = useRef("");

  const poll = useCallback(async () => {
    try {
      const d = await api.diff();
      const sig = JSON.stringify(d.diff);
      if (sig !== signature.current) {
        signature.current = sig;
        setDiff(d);
        setVersion((v) => v + 1);
      }
    } catch {
      // API briefly unavailable (restart, reset): keep the last state and retry.
    }
  }, []);

  useEffect(() => {
    poll();
    const t = setInterval(poll, POLL_MS);
    return () => clearInterval(t);
  }, [poll]);

  const value = useMemo<Live>(() => {
    const ids = new Map<string, Set<number>>();
    const newMail = new Set<number>();
    let total = 0;
    for (const [table, d] of Object.entries(diff?.diff ?? {})) {
      const set = new Set<number>();
      for (const row of d.added) set.add(row.id as number);
      for (const c of d.changed) set.add(c.id);
      ids.set(table, set);
      total += d.added.length + d.removed.length + d.changed.length;
      if (table === "emails") for (const row of d.added) newMail.add(row.thread_id as number);
    }
    return {
      version,
      diff,
      total,
      touched: (table, id) => ids.get(table)?.has(id) ?? false,
      threadHasNewEmail: (id) => newMail.has(id),
      refresh: () => {
        signature.current = "";
        poll();
      },
    };
  }, [diff, version, poll]);

  return <LiveContext.Provider value={value}>{children}</LiveContext.Provider>;
}

export function useLive(): Live {
  const ctx = useContext(LiveContext);
  if (!ctx) throw new Error("useLive outside LiveProvider");
  return ctx;
}

/** Fetch on mount and whenever the world changes. */
export function useLiveQuery<T>(fetcher: () => Promise<T>, deps: unknown[] = []) {
  const { version } = useLive();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    fetcher()
      .then((d) => {
        if (!cancelled) {
          setData(d);
          setError(null);
        }
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version, ...deps]);
  return { data, error };
}
