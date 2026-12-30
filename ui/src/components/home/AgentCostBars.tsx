import { agentName } from "@/lib/agentName";
import { formatUsd } from "@/lib/format";
import { agentHue, HUE_SOLID } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";

/** Cost per agent as bars in the agent's own hue, largest first, each labeled with its amount. */
export function AgentCostBars({ perAgent }: { perAgent: Record<string, string> }) {
  const rows = Object.entries(perAgent)
    .map(([agent, cost]) => ({ agent, cost: Number(cost) }))
    .filter((r) => r.cost > 0)
    .sort((a, b) => b.cost - a.cost);
  if (rows.length === 0) return <p className="text-muted-foreground text-sm">No cost yet.</p>;
  const max = rows[0]!.cost;
  return (
    <ul className="flex flex-col gap-2.5">
      {rows.map((r) => (
        <li
          key={r.agent}
          data-testid={`agent-cost-${r.agent}`}
          className="grid grid-cols-[7rem_1fr_4.5rem] items-center gap-3 text-sm"
        >
          <span className="flex items-center gap-2 capitalize">
            <AgentIcon agent={r.agent} className="text-muted-foreground size-3.5" />
            {agentName(r.agent)}
          </span>
          <div className="h-2.5" title={`${r.agent}: ${formatUsd(String(r.cost))}`}>
            <div
              className={cn("h-full rounded-r-[4px]", HUE_SOLID[agentHue(r.agent)])}
              style={{ width: `${Math.max((r.cost / max) * 100, 2)}%` }}
            />
          </div>
          <span data-field="cost" className="text-right font-mono font-semibold tabular-nums">
            {formatUsd(String(r.cost))}
          </span>
        </li>
      ))}
    </ul>
  );
}
