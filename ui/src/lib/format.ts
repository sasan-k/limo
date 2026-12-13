import type { Run } from "@/api/types";

/** "0.400000" → "$0.40" (API money is a 6-place decimal string). */
export function formatUsd(amount: string): string {
  return `$${Number(amount).toFixed(2)}`;
}

/** 52000 → "52,000 tokens". */
export function formatTokens(tokens: number): string {
  return `${tokens.toLocaleString("en-US")} tokens`;
}

/** 52000 → "52k", 1_250_000 → "1.3M", 800 → "800" (compact cards; the full count goes in the title). */
export function formatTokensShort(tokens: number): string {
  if (tokens >= 1_000_000) return `${(tokens / 1_000_000).toFixed(1)}M`;
  if (tokens >= 1000) return `${Math.round(tokens / 1000)}k`;
  return String(tokens);
}

/** 240 → "4 min", 45 → "45 s", null → "running". */
export function formatDuration(seconds: number | null): string {
  if (seconds === null) return "running";
  if (seconds < 60) return `${seconds} s`;
  return `${Math.round(seconds / 60)} min`;
}

/** Every time the UI shows is US Eastern (EST/EDT, daylight saving handled by the browser). */
const EASTERN = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZoneName: "short",
});

function easternParts(iso: string): Record<string, string> {
  const parts = EASTERN.formatToParts(new Date(iso));
  return Object.fromEntries(parts.map((p) => [p.type, p.value]));
}

/** ISO-8601 → "11-26 09:05" in Eastern time, for compact cards (the full time goes in the title); null → "—". */
export function formatShortTime(iso: string | null): string {
  if (iso === null) return "—";
  const p = easternParts(iso);
  return `${p.month}-${p.day} ${p.hour}:${p.minute}`;
}

/** How long ago, in one unit: "40 seconds ago", "1 minute ago", "3 hours ago", "2 days ago"; null → "—". */
export function formatAgo(iso: string | null, now: number): string {
  if (iso === null) return "—";
  const s = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
  const [n, unit] =
    s < 60
      ? [s, "second"]
      : s < 3600
        ? [Math.floor(s / 60), "minute"]
        : s < 86400
          ? [Math.floor(s / 3600), "hour"]
          : [Math.floor(s / 86400), "day"];
  return `${n} ${unit}${n === 1 ? "" : "s"} ago`;
}

/** ISO-8601 → "2026-11-26 09:05 EST" (EDT in summer); null → "—". */
export function formatTime(iso: string | null): string {
  if (iso === null) return "—";
  const p = easternParts(iso);
  return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute} ${p.timeZoneName}`;
}

/** A run's tokens across input, output and cache reads and writes; 0 before any usage is recorded. */
export function totalTokens(run: Pick<Run, "tokens">): number {
  const t = run.tokens;
  return t ? t.input + t.output + t.cache_read + t.cache_write : 0;
}

/** "awaiting_approval" → "awaiting approval" (ticket status for display). */
export function statusLabel(status: string): string {
  return status.split("_").join(" ");
}
