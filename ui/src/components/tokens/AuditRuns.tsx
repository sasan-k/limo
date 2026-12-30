import type { RunAudit, TokenAudit } from "@/api/types";
import { StatusBadge } from "@/components/StatusBadge";
import { RunTurns } from "@/components/tokens/RunTurns";
import { CELL, NUM, total } from "@/components/tokens/shared";
import { agentName } from "@/lib/agentName";
import { formatTokens, formatTokensShort, formatUsd } from "@/lib/format";
import { AgentIcon } from "@/lib/icons";

const COLUMNS = ["tokens", "cache read", "cache write", "output", "cost", "turns", "tool calls"];

function RunCells({ run, max }: { run: RunAudit; max: number }) {
  const t = run.tokens;
  const sum = total(t);
  return (
    <tr className="border-t border-border">
      <td className={CELL}>
        <span className="flex items-center gap-1.5">
          <AgentIcon agent={run.agent} className="size-4" />
          {agentName(run.agent)}
          <span className="text-muted-foreground font-mono text-xs">
            {run.ticket ?? run.requirement ?? ""} #{run.attempt}
          </span>
        </span>
      </td>
      <td className={CELL}>
        <StatusBadge kind="run" status={run.status} />
      </td>
      <td className={`${CELL} w-40`}>
        <span
          className="bg-hue-4-solid block h-2 rounded-r-sm"
          style={{ width: `${Math.max(2, (sum / max) * 100)}%` }}
        />
      </td>
      <td className={NUM} title={formatTokens(sum)}>
        {formatTokensShort(sum)}
      </td>
      <td className={NUM}>{formatTokensShort(t.cache_read)}</td>
      <td className={NUM}>{formatTokensShort(t.cache_write)}</td>
      <td className={NUM}>{formatTokensShort(t.output)}</td>
      <td className={NUM}>{formatUsd(run.cost ?? "0")}</td>
      <td className={NUM}>{run.transcript ? run.turns : "–"}</td>
      <td className={NUM}>
        {run.tool_calls}
        {run.failed_calls > 0 && <span className="text-tone-danger-fg"> ({run.failed_calls} failed)</span>}
      </td>
    </tr>
  );
}

/** Every run of the scope, oldest first, with its share of the tokens and its turns. */
export function AuditRuns({ audit }: { audit: TokenAudit }) {
  const max = Math.max(1, ...audit.runs.map((r) => total(r.tokens)));
  return (
    <section className="bg-card flex flex-col gap-3 rounded-lg p-4 shadow-xs">
      <h2 className="text-sm font-semibold">Where the tokens went</h2>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-muted-foreground text-xs">
            <th className={CELL}>run</th>
            <th className={CELL}>result</th>
            <th className={CELL}>share</th>
            {COLUMNS.map((c) => (
              <th key={c} className={NUM}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {audit.runs.map((r) => [
            <RunCells key={r.run_id} run={r} max={max} />,
            <tr key={`${r.run_id}-turns`}>
              <td colSpan={10} className="px-2 pb-3">
                <RunTurns run={r} />
              </td>
            </tr>,
          ])}
        </tbody>
      </table>
      {audit.by_tool.length > 0 && (
        <p className="text-muted-foreground text-xs">
          By tool (calls · tokens re-sent on later turns):{" "}
          {audit.by_tool
            .map((s) => `${s.tool} ${s.calls} · ${formatTokensShort(s.resent_tokens)}`)
            .join(" — ")}
        </p>
      )}
    </section>
  );
}
