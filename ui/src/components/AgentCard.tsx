import { CalendarClock, Coins, RotateCcw, Ticket, Timer, Zap, type LucideIcon } from "lucide-react";

import type { AgentCard as AgentCardData } from "@/api/types";
import { ModelPicker } from "@/components/ModelPicker";
import { StatusBadge } from "@/components/StatusBadge";
import { agentName } from "@/lib/agentName";
import {
  formatDuration,
  formatShortTime,
  formatTime,
  formatTokens,
  formatTokensShort,
  formatUsd,
} from "@/lib/format";
import { agentHue, HUE_BORDER, HUE_SOFT, HUE_SOLID, HUE_TEXT } from "@/lib/hues";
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
  return (
    <header className={cn("flex items-start gap-3", working ? "p-4" : "p-3", HUE_SOFT[hue])}>
      <span
        className={cn(
          "grid shrink-0 place-items-center rounded-md text-white shadow-sm",
          working ? "size-12" : "size-10",
          HUE_SOLID[hue],
        )}
      >
        <AgentIcon agent={card.agent} className={working ? "size-6" : "size-5"} />
      </span>
      <div className="flex min-w-0 flex-1 flex-col">
        <h3 className={cn("leading-6 font-semibold capitalize", working ? "text-xl" : "text-lg")}>
          {agentName(card.agent)}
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
    <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5">
      <Fact icon={Ticket} label="ticket" value={card.ticket ?? card.requirement ?? "—"} />
      <Fact icon={Zap} label="last run" value={run.tokens[0]} title={run.tokens[1]} />
      <Fact icon={Timer} label="duration" value={run.duration[0]} />
      <Fact icon={RotateCcw} label="tries" value={run.tries[0]} />
      <Fact icon={CalendarClock} label="finished" value={run.finished[0]} title={run.finished[1]} />
    </dl>
  );
}

/** The agent's spend on its current ticket, as the card's big number. */
function Cost({ card }: { card: AgentCardData }) {
  const hue = agentHue(card.agent);
  return (
    <div title={`cost: ${formatUsd(card.cost)}`} className="flex items-baseline gap-1.5">
      <Coins aria-hidden className={cn("size-4 self-center", HUE_TEXT[hue])} />
      <span className="sr-only">cost</span>
      <span data-field="cost" className="font-mono text-2xl font-light tabular-nums">
        {formatUsd(card.cost)}
      </span>
    </div>
  );
}

/** One agent in its own hue: a tinted header (solid icon tile, name, model picker, state), its cost as a big
 * number, then its work and last run as icon facts. Working cards are larger and glow; stuck ones turn red. */
export function AgentCard({ card, working = false }: { card: AgentCardData; working?: boolean }) {
  const hue = agentHue(card.agent);
  return (
    <section
      data-testid={`agent-card-${card.agent}`}
      data-state={card.state}
      aria-label={`agent ${card.agent}`}
      className={cn(
        "group bg-card text-card-foreground flex flex-col overflow-hidden rounded-lg border-2 shadow-sm transition-shadow hover:shadow-md",
        HUE_BORDER[hue],
        working && "glow-active border-tone-info-solid",
        card.state === "stuck" && "border-tone-danger-solid",
      )}
    >
      <Header card={card} working={working} />
      <div className={cn("flex flex-col gap-3", working ? "p-4" : "p-3")}>
        <Cost card={card} />
        <Facts card={card} />
      </div>
    </section>
  );
}
