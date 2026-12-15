import {
  ArrowRight,
  CircleCheck,
  CircleX,
  GitMerge,
  GitPullRequest,
  MessageSquare,
  ThumbsUp,
  Ticket,
} from "lucide-react";
import type { ReactNode } from "react";
import { useState } from "react";

import { useResolverAudit } from "@/api/resolver";
import type { TicketDetail } from "@/api/types";
import { EndBody, FeedbackBody, MrBody, TicketedBody } from "@/components/StepEvents";
import { TurnDetail } from "@/components/TurnDetail";
import { formatAgo, formatTime, formatTokens, formatUsd } from "@/lib/format";
import { AgentIcon } from "@/lib/icons";
import { TONE_SOLID } from "@/lib/status";
import { steps, type Step } from "@/lib/steps";
import { decides, turns } from "@/lib/turns";
import { cn } from "@/lib/utils";

const RUN = "oklch(0.88 0.1 145)"; // every run the same fill: its outcome is the dot on its corner
const RESOLVER = "var(--hue-6-border)"; // the resolver and the triage judge in the resolver's pink (its agent hue), apart from the stage runs
const PLAN = "var(--hue-3-border)"; // a plan run in the Plan agent's amber (its agent hue)
const EVENT = "oklch(0.9 0 0)"; // a step that is no run (ticketed, a review, the MR): it spends nothing

function fillOf(step: Step): string {
  if (step.kind !== "run") return EVENT;
  if (decides(step.turn.run)) return RESOLVER;
  return step.turn.run.agent === "plan" ? PLAN : RUN;
}

function IconOf({ step }: { step: Step }) {
  const cls = "size-8";
  if (step.kind === "run") return <AgentIcon agent={step.turn.run.agent} className={cls} />;
  if (step.kind === "ticketed") return <Ticket aria-hidden className={cls} />;
  if (step.kind === "feedback") {
    if (step.sort === "approved") return <ThumbsUp aria-hidden className={cls} />;
    if (step.sort === "ci" || step.sort === "conflict") return <CircleX aria-hidden className={cls} />;
    return <MessageSquare aria-hidden className={cls} />;
  }
  if (step.kind === "merged") return <GitMerge aria-hidden className={cls} />;
  if (step.kind === "closed") return <CircleCheck aria-hidden className={cls} />;
  return <GitPullRequest aria-hidden className={cls} />;
}

function hover(step: Step): string {
  if (step.kind !== "run") return `${step.title} · ${step.headline}`;
  const t = step.turn;
  return `${t.title} · ${t.outcome.text} · ${formatTokens(t.tokens)} tokens · ${formatUsd(String(t.cost))}`;
}

/** How long ago the step happened, under its name (the exact time on hover). */
function StepTime({ at, now }: { at: string | null; now: number }) {
  return (
    <time
      data-testid="step-time"
      dateTime={at ?? undefined}
      title={at ? formatTime(at) : undefined}
      className="text-muted-foreground font-mono text-[11px] leading-none"
    >
      {formatAgo(at, now)}
    </time>
  );
}

/** What a run spent, under its time. */
function StepCost({ cost }: { cost: number }) {
  return (
    <span data-testid="step-cost" className="font-mono text-[11px] leading-none font-semibold">
      {formatUsd(String(cost))}
    </span>
  );
}

function Circle(props: { step: Step; selected: boolean; now: number; onClick: () => void }) {
  const { step, selected } = props;
  const said = step.kind === "run" ? step.turn.outcome.text : step.headline;
  return (
    <button
      type="button"
      aria-pressed={selected}
      aria-label={`${step.title} ${said}`}
      title={hover(step)}
      onClick={props.onClick}
      className="group flex w-24 flex-col items-center gap-1.5 text-center"
    >
      <span
        data-testid="turn-circle"
        style={{ backgroundColor: fillOf(step) }}
        className="relative flex size-18 items-center justify-center rounded-full text-black/80 transition group-hover:brightness-95"
      >
        <IconOf step={step} />
        {step.kind === "run" && (
          <span
            aria-hidden
            className={cn(
              "ring-background absolute top-0.5 right-0.5 size-4 rounded-full ring-2",
              TONE_SOLID[step.tone],
              step.tone === "progress" && "motion-safe:animate-pulse",
            )}
          />
        )}
      </span>
      <span className={cn("text-xs leading-tight", selected ? "font-semibold" : "text-muted-foreground")}>
        {step.title}
      </span>
      <StepTime at={step.at} now={props.now} />
      {step.kind === "run" && <StepCost cost={step.turn.cost} />}
    </button>
  );
}

/** One step opened: its name and time, its headline in one line, then what it holds. */
function StepPanel(props: { project: string; detail: TicketDetail; step: Step; now: number }) {
  const { project, detail, step } = props;
  const { at } = step;
  let body: ReactNode;
  if (step.kind === "run") body = <TurnDetail project={project} ticket={detail.ticket.id} turn={step.turn} />;
  else if (step.kind === "ticketed") body = <TicketedBody project={project} detail={detail} />;
  else if (step.kind === "feedback") body = <FeedbackBody step={step} detail={detail} />;
  else if (step.kind === "mr") body = <MrBody step={step} detail={detail} />;
  else body = <EndBody detail={detail} />;
  return (
    <div data-testid="turn-detail" className="flex flex-col gap-3 rounded-xl border border-border p-4">
      <h4 className="flex flex-wrap items-center gap-x-3 text-sm font-semibold">
        <span>
          {step.title}
          {step.kind === "run" && (
            <span className="text-muted-foreground ml-1 font-mono text-xs font-normal">#{step.turn.n}</span>
          )}
        </span>
        {at && (
          <span title={formatTime(at)} className="text-muted-foreground text-xs font-normal">
            {formatAgo(at, props.now)}
          </span>
        )}
      </h4>
      <p data-testid="step-headline" className="text-base font-medium">
        {step.headline}
      </p>
      {body}
    </div>
  );
}

/** The ticket's story as steps in a flow, oldest first, each with its time: Ticketed, every run, each push to
 * its MR, each piece of feedback, the merge and the close.
 * Pressing a step opens it below: a one-line headline, then what it holds (why a run ran, what it did, how
 * it ended), then what to dig into for its kind. The latest step starts selected. */
export function TicketTurns(props: { project: string; detail: TicketDetail; now: number }) {
  const { project, detail, now } = props;
  const audits = useResolverAudit(project, detail.ticket.id);
  const all = [...detail.runs, ...(detail.shared_runs ?? [])].sort((a, b) =>
    b.created_at.localeCompare(a.created_at),
  );
  const list = steps(detail, turns(all, detail.moves, Array.isArray(audits.data) ? audits.data : []));
  const [picked, setPicked] = useState<string | null>(null);
  const shown = list.find((s) => s.key === picked) ?? list.at(-1);
  const runs = detail.runs.length;
  return (
    <section aria-label="turns" className="flex flex-col gap-3">
      <h3 className="text-sm font-semibold">
        Steps{" "}
        <span className="text-muted-foreground font-normal">
          · {runs ? `${runs} run${runs === 1 ? "" : "s"}` : "No runs yet."}
        </span>
      </h3>
      <ol aria-label="steps in order" className="flex flex-wrap items-start gap-y-3">
        {list.map((s, i) => (
          <li key={s.key} className="flex items-start">
            {i > 0 && <ArrowRight aria-hidden className="text-muted-foreground mt-7 size-4" />}
            <Circle step={s} selected={s === shown} now={now} onClick={() => setPicked(s.key)} />
          </li>
        ))}
      </ol>
      {shown && <StepPanel key={shown.key} project={project} detail={detail} step={shown} now={now} />}
    </section>
  );
}
