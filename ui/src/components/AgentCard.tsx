import { CalendarClock, Coins, RotateCcw, Ticket, Timer, Zap, type LucideIcon } from "lucide-react";

import type { AgentCard as AgentCardData } from "@/api/types";
import { ModelPicker } from "@/components/ModelPicker";
import { StatusBadge } from "@/components/StatusBadge";
import {
  formatDuration,
  formatShortTime,
  formatTime,
  formatTokens,
  formatTokensShort,
  formatUsd,
} from "@/lib/format";
import { agentHue, HUE_SOFT, HUE_SOFT_ON_HOVER } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";

/** One fact as icon + value; the label is for screen readers and the tooltip. */
function Fact(props: { icon: LucideIcon; label: string; value: string; title?: string }) {
  const Icon = props.icon;
  return (
    <div
      title={`${props.label}: ${props.title ?? props.value}`}
      className="flex min-w-0 items-center gap-1.5"
    >
      <Icon aria-hidden className="text-muted-foreground size-3.5 shrink-0" />
      <dt className="sr-only">{props.label}</dt>
      <dd data-field={props.label} className="truncate font-mono text-xs tabular-nums">
        {props.value}
      </dd>
    </div>
  );
}

function Header({ card, working }: { card: AgentCardData; working: boolean }) {
  const hue = agentHue(card.agent);
  const tile =
    card.state === "idle" ? `bg-muted text-muted-foreground ${HUE_SOFT_ON_HOVER[hue]}` : HUE_SOFT[hue];
  return (
    <header className="flex items-start gap-2.5">
      <span
        className={cn(
          "grid shrink-0 place-items-center rounded-sm transition-colors",
          working ? "size-10" : "size-8",
          tile,
        )}
      >
        <AgentIcon agent={card.agent} className={working ? "size-5" : "size-4"} />
      </span>
      <div className="flex min-w-0 flex-1 flex-col">
        <h3
          className={cn(
            "leading-5 font-semibold capitalize",
            working ? "text-base" : "text-sm",
            card.state === "idle" && "text-muted-foreground group-hover:text-foreground",
          )}
        >
          {card.agent}
        </h3>
        <ModelPicker agent={card.agent} model={card.model} />
      </div>
      <StatusBadge kind="agent" status={card.state} field="state" />
    </header>
  );
}

type LastRun = NonNullable<AgentCardData["last_run"]>;

/** Last-run facts as display strings: [value, title]; all "—" before any run. */
function runFacts(
  run: LastRun | null,
): Record<"tokens" | "duration" | "tries" | "finished", [string, string]> {
  if (run === null)
    return { tokens: ["—", "—"], duration: ["—", "—"], tries: ["—", "—"], finished: ["—", "—"] };
  const duration = formatDuration(run.duration_s);
  return {
    tokens: [formatTokensShort(run.tokens), formatTokens(run.tokens)],
    duration: [duration, duration],
    tries: [String(run.tries), String(run.tries)],
    finished: [formatShortTime(run.finished_at), formatTime(run.finished_at)],
  };
}

function Facts({ card }: { card: AgentCardData }) {
  const run = runFacts(card.last_run);
  return (
    <dl
      className={cn(
        "grid grid-cols-2 gap-x-3 gap-y-1.5 border-t border-border pt-2.5",
        card.state === "idle" && "text-muted-foreground group-hover:text-foreground",
      )}
    >
      <Fact icon={Ticket} label="ticket" value={card.ticket ?? card.requirement ?? "—"} />
      <Fact icon={Coins} label="cost" value={formatUsd(card.cost)} />
      <Fact icon={Zap} label="last run" value={run.tokens[0]} title={run.tokens[1]} />
      <Fact icon={Timer} label="duration" value={run.duration[0]} />
      <Fact icon={RotateCcw} label="tries" value={run.tries[0]} />
      <Fact icon={CalendarClock} label="finished" value={run.finished[0]} title={run.finished[1]} />
    </dl>
  );
}

/** One agent: icon tile, name, model picker and state, then its work, cost and last run as icon facts.
 * Working cards are larger and glow; idle ones recede (gray tile, muted surface) until hovered (REQ-39). */
export function AgentCard({ card, working = false }: { card: AgentCardData; working?: boolean }) {
  return (
    <section
      data-testid={`agent-card-${card.agent}`}
      data-state={card.state}
      aria-label={`agent ${card.agent}`}
      className={cn(
        "group text-card-foreground flex flex-col gap-3 rounded-md border shadow-xs transition-colors",
        working ? "bg-card glow-active border-tone-info-solid gap-4 p-4" : "p-3",
        card.state === "idle" && "bg-muted border-border hover:bg-card shadow-none hover:shadow-sm",
        card.state === "stuck" && "bg-tone-danger-bg border-tone-danger-solid",
      )}
    >
      <Header card={card} working={working} />
      <Facts card={card} />
    </section>
  );
}
