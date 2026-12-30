import type { Run, TicketSpend } from "@/api/types";
import { agentName } from "@/lib/agentName";
import { formatTokens, formatTokensShort, formatUsd, totalTokens } from "@/lib/format";
import { agentHue, HUE_SOFT } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";

type AgentSpend = { agent: string; runs: number; micros: number; tokens: number; tools: number };

/** Spend per agent on this ticket: its runs, in the order each agent first ran, then what it cost outside
 * them (a token audit of it, its share of a batch plan, Summarize calls). */
export function agentSpend(runs: Run[], other: TicketSpend[] = []): AgentSpend[] {
  const byAgent = new Map<string, AgentSpend>();
  const row = (agent: string) => byAgent.get(agent) ?? { agent, runs: 0, micros: 0, tokens: 0, tools: 0 };
  for (const run of [...runs].reverse()) {
    const r = row(run.agent);
    r.runs += 1;
    r.micros += Math.round(Number(run.cost ?? 0) * 1e6);
    r.tokens += totalTokens(run);
    r.tools += run.tool_calls ?? 0;
    byAgent.set(run.agent, r);
  }
  for (const spend of other) {
    const r = row(spend.agent);
    r.runs += spend.calls;
    r.micros += Math.round(Number(spend.cost) * 1e6);
    r.tokens += totalTokens({ tokens: spend.tokens });
    byAgent.set(spend.agent, r);
  }
  return [...byAgent.values()];
}

/** The ticket's whole cost, tokens and tool calls: its runs plus what it cost outside them. */
export function ticketTotals(runs: Run[], other: TicketSpend[] = []) {
  const rows = agentSpend(runs, other);
  return {
    micros: rows.reduce((t, r) => t + r.micros, 0),
    tokens: rows.reduce((t, r) => t + r.tokens, 0),
    tools: rows.reduce((t, r) => t + r.tools, 0),
  };
}

const usd = (micros: number) => formatUsd(String(micros / 1e6));

/** "2 runs"; Summarize is not a run: "2 calls". */
function count(row: AgentSpend): string {
  const unit = row.agent === "summary" ? "call" : "run";
  return `${row.runs} ${unit}${row.runs === 1 ? "" : "s"}`;
}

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
        {agentName(row.agent)}
      </span>
      <span className="font-mono font-semibold tabular-nums">{usd(row.micros)}</span>
      <span className="text-muted-foreground">{count(row)}</span>
      <span title={formatTokens(row.tokens)} className="text-muted-foreground font-mono tabular-nums">
        {formatTokensShort(row.tokens)} tok
      </span>
      <span className="text-muted-foreground">{row.tools} calls</span>
    </li>
  );
}

/** What each agent spent on the ticket, as one row of small pills under its total cost and tokens. */
export function AgentCosts({ runs, other }: { runs: Run[]; other?: TicketSpend[] }) {
  const rows = agentSpend(runs, other);
  if (rows.length === 0) return null;
  return (
    <ul aria-label="cost by agent" className="flex flex-wrap gap-1.5">
      {rows.map((r) => (
        <AgentPill key={r.agent} row={r} />
      ))}
    </ul>
  );
}
