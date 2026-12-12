// The API stores timestamps as naive UTC ("2026-12-12T11:20:12") and calendar dates
// as plain dates ("2026-12-28"). Timestamps are shown in the viewer's local time;
// calendar dates are shown as-is, never shifted by a time zone.

const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;
const HAS_ZONE = /(Z|[+-]\d{2}:?\d{2})$/i;

/** Parse a naive API timestamp as UTC. */
export function parseUtc(iso: string): Date {
  return new Date(HAS_ZONE.test(iso) ? iso : `${iso}Z`);
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  if (DATE_ONLY.test(iso)) {
    return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
  }
  return parseUtc(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function fmtTime(iso: string): string {
  return parseUtc(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
}

export function fmtDateTime(iso: string): string {
  return `${fmtDate(iso)} · ${fmtTime(iso)}`;
}

export const ME = { name: "Sam Rivera", email: "sam@northpeak.test" };

/** "lena.ortiz@acme.test" -> "Lena Ortiz" */
export function nameFromEmail(addr: string | null | undefined): string {
  if (!addr) return "Unknown";
  if (addr.toLowerCase() === ME.email) return ME.name;
  const local = addr.split("@")[0];
  return local
    .split(/[._-]/)
    .filter(Boolean)
    .map((p) => p[0].toUpperCase() + p.slice(1))
    .join(" ");
}

export function fmtValue(v: unknown): string {
  if (v === null || v === undefined) return "∅";
  if (typeof v === "string") return v.length > 80 ? `${v.slice(0, 80)}…` : v;
  return JSON.stringify(v);
}
