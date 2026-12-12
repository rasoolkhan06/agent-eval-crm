// Display currency. Amounts are stored and served in USD; this only changes how the
// UI shows them, using fixed rates so the sandbox stays deterministic.

import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

export const CURRENCIES = {
  USD: { rate: 1, locale: "en-US", label: "US dollar" },
  EUR: { rate: 0.92, locale: "en-IE", label: "Euro" },
  GBP: { rate: 0.79, locale: "en-GB", label: "British pound" },
  INR: { rate: 84, locale: "en-IN", label: "Indian rupee" },
} as const;

export type CurrencyCode = keyof typeof CURRENCIES;

const STORAGE_KEY = "agent-eval-crm.currency";

function initial(): CurrencyCode {
  const saved = localStorage.getItem(STORAGE_KEY);
  return saved && saved in CURRENCIES ? (saved as CurrencyCode) : "USD";
}

const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });

interface Currency {
  code: CurrencyCode;
  setCode: (code: CurrencyCode) => void;
  /** Format a stored USD amount in the display currency. */
  money: (usdAmount: number) => string;
  /** Tooltip text with the stored value, when it differs from what is shown. */
  stored: (usdAmount: number) => string | undefined;
}

const CurrencyContext = createContext<Currency | null>(null);

export function CurrencyProvider({ children }: { children: ReactNode }) {
  const [code, setCodeState] = useState<CurrencyCode>(initial);

  const value = useMemo<Currency>(() => {
    const { rate, locale } = CURRENCIES[code];
    const fmt = new Intl.NumberFormat(locale, { style: "currency", currency: code, maximumFractionDigits: 0 });
    return {
      code,
      setCode: (c) => {
        localStorage.setItem(STORAGE_KEY, c);
        setCodeState(c);
      },
      money: (n) => fmt.format(Math.round(n * rate)),
      stored: (n) => (code === "USD" ? undefined : `Stored as ${usd.format(n)} (USD), shown at a fixed rate of ${rate}`),
    };
  }, [code]);

  return <CurrencyContext.Provider value={value}>{children}</CurrencyContext.Provider>;
}

export function useCurrency(): Currency {
  const ctx = useContext(CurrencyContext);
  if (!ctx) throw new Error("useCurrency outside CurrencyProvider");
  return ctx;
}

export function CurrencySelect() {
  const { code, setCode } = useCurrency();
  return (
    <select className="currency-select" value={code} aria-label="Display currency"
            title="Display currency. Amounts are stored in USD and converted at fixed rates."
            onChange={(e) => setCode(e.target.value as CurrencyCode)}>
      {(Object.keys(CURRENCIES) as CurrencyCode[]).map((c) => (
        <option key={c} value={c}>{c}</option>
      ))}
    </select>
  );
}
