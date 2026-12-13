import type { Run } from "@/api/types";
import { formatTokens, formatTokensShort, formatUsd, totalTokens } from "@/lib/format";
import { agentHue, HUE_SOFT } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";

type AgentSpend = { agent: string; runs: number; micros: number; tokens: number; tools: number };

/** Spend per agent on this ticket, from its runs, in the order each agent first ran. */
export function agentSpend(runs: Run[]): AgentSpend[] {
  const byAgent = new Map<string, AgentSpend>();
  for (const run of [...runs].reverse()) {
    const row = byAgent.get(run.agent) ?? { agent: run.agent, runs: 0, micros: 0, tokens: 0, tools: 0 };
    row.runs += 1;
    row.micros += Math.round(Number(run.cost ?? 0) * 1e6);
    row.tokens += totalTokens(run);
    row.tools += run.tool_calls ?? 0;
    byAgent.set(run.agent, row);
  }
  return [...byAgent.values()];
}

const usd = (micros: number) => formatUsd(String(micros / 1e6));

/** One agent's spend in a compact pill: agent, $, runs, tokens, tool calls. */
function AgentPill({ row }: { row: AgentSpend }) {
  return (
    <li
      data-testid={`cost-${row.agent}`}
      className="bg-muted flex items-center gap-2 rounded-full py-0.5 pr-3 pl-1 text-xs"
    >
      <span
        className={cn(
          "flex items-center gap-1 rounded-full px-1.5 leading-5 capitalize",
          HUE_SOFT[agentHue(row.agent)],
        )}
      >
        <AgentIcon agent={row.agent} className="size-3" />
        {row.agent}
      </span>
      <span className="font-mono font-semibold tabular-nums">{usd(row.micros)}</span>
      <span className="text-muted-foreground">{row.runs === 1 ? "1 run" : `${row.runs} runs`}</span>
      <span title={formatTokens(row.tokens)} className="text-muted-foreground font-mono tabular-nums">
        {formatTokensShort(row.tokens)} tok
      </span>
      <span className="text-muted-foreground">{row.tools} calls</span>
    </li>
  );
}

/** What each agent spent on the ticket, as one row of small pills under its total cost and tokens. */
export function AgentCosts({ runs }: { runs: Run[] }) {
  const rows = agentSpend(runs);
  if (rows.length === 0) return null;
  return (
    <ul aria-label="cost by agent" className="flex flex-wrap gap-1.5">
      {rows.map((r) => (
        <AgentPill key={r.agent} row={r} />
      ))}
    </ul>
  );
}
