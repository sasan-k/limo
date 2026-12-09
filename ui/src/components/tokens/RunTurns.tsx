import type { AuditTurn, RunAudit } from "@/api/types";
import { toolList } from "@/components/tokens/shared";
import { formatTokens, formatTokensShort } from "@/lib/format";

const MISSED = 1024; // tokens: below this a miss is noise (the API caches no smaller part)

function missed(t: AuditTurn): boolean {
  return t.turn > 1 && t.missed_cache >= MISSED;
}

function turnTitle(t: AuditTurn): string {
  const parts = [
    `session ${t.session} turn ${t.turn}: ${formatTokens(t.context_tokens)} sent`,
    `${formatTokensShort(t.cache_read_tokens)} from cache`,
  ];
  if (missed(t)) parts.push(`${formatTokensShort(t.missed_cache)} missed the cache`);
  if (t.gap_s != null) parts.push(`${Math.round(t.gap_s)} s after the previous turn`);
  return [parts.join(", "), ...t.tools].join("\n");
}

function TurnBars({ run }: { run: RunAudit }) {
  const max = Math.max(1, ...run.turn_rows.map((t) => t.context_tokens));
  return (
    <div
      role="img"
      aria-label={`prompt size per turn, ${run.agent} run`}
      className="flex h-14 items-end gap-0.5"
    >
      {run.turn_rows.map((t) => (
        <span
          key={`${t.session}-${t.turn}`}
          title={turnTitle(t)}
          className={`min-w-1 flex-1 rounded-t-sm ${missed(t) ? "bg-tone-warning-solid" : "bg-hue-4-solid"}`}
          style={{ height: `${Math.max(4, (t.context_tokens / max) * 100)}%` }}
        />
      ))}
    </div>
  );
}

/** One run's turns as bars (from its transcript), or what is known without one. */
export function RunTurns({ run }: { run: RunAudit }) {
  if (!run.transcript)
    return (
      <p className="text-muted-foreground text-xs">
        No transcript: tools {toolList(run.tools)}; per-turn detail unknown.
      </p>
    );
  const sessions = `${run.sessions} session${run.sessions === 1 ? "" : "s"}`;
  return (
    <details>
      <summary className="text-muted-foreground hover:text-foreground cursor-pointer text-xs">
        {sessions} · fixed part {formatTokensShort(run.fixed_tokens)} · tools {toolList(run.tools)}
      </summary>
      <div className="mt-2 flex flex-col gap-1 text-xs">
        <TurnBars run={run} />
        <p className="text-muted-foreground">
          Prompt sent per turn; tomato = a turn that missed the cache. Hover a bar for its tools.
        </p>
      </div>
    </details>
  );
}
