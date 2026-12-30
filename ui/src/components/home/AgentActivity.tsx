import type { AgentCard } from "@/api/types";
import { StatusBadge } from "@/components/StatusBadge";
import { agentName } from "@/lib/agentName";
import { formatUsd } from "@/lib/format";
import { agentHue, HUE_SOFT } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";

const ORDER = { active: 0, stuck: 1, idle: 2 } as const;

/** What the agent is on: ticket or requirement, with the project when it is not this one. */
function workOf(card: AgentCard, project: string): string {
  if (card.state === "idle") return "";
  const work = card.ticket ?? card.requirement ?? "";
  return card.project && card.project !== project ? `${card.project} · ${work}` : work;
}

function Row({ card, project }: { card: AgentCard; project: string }) {
  const idle = card.state === "idle";
  return (
    <li
      data-testid={`activity-${card.agent}`}
      className={cn(
        "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm",
        card.state === "active" && "glow-active bg-card",
      )}
    >
      <span
        className={cn(
          "grid size-7 shrink-0 place-items-center rounded-md",
          idle ? "bg-muted text-muted-foreground" : HUE_SOFT[agentHue(card.agent)],
        )}
      >
        <AgentIcon agent={card.agent} className="size-4" />
      </span>
      <span className={cn("font-medium capitalize", idle && "text-muted-foreground")}>
        {agentName(card.agent)}
      </span>
      <span className="text-muted-foreground min-w-0 flex-1 truncate font-mono text-xs">
        {workOf(card, project)}
      </span>
      <span className="text-muted-foreground font-mono text-xs tabular-nums">{formatUsd(card.cost)}</span>
      <StatusBadge kind="agent" status={card.state} />
    </li>
  );
}

/** Every agent, working ones first (glowing), then stuck, then idle. */
export function AgentActivity({ cards, project }: { cards: AgentCard[]; project: string }) {
  const sorted = [...cards].sort((a, b) => ORDER[a.state] - ORDER[b.state]);
  return (
    <ul className="flex flex-col gap-1">
      {sorted.map((card) => (
        <Row key={card.agent} card={card} project={project} />
      ))}
    </ul>
  );
}
