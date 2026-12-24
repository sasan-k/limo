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

const INK = "rgb(0 0 0 / 0.8)"; // on the fixed light fills
const RUN = { bg: "oklch(0.88 0.1 145)", fg: INK }; // every run the same fill: its outcome is the dot after its name
const RESOLVER = { bg: "var(--hue-6-border)", fg: "var(--plum-12)" }; // the resolver and the triage judge in the resolver's pink (its agent hue), apart from the stage runs
const PLAN = { bg: "var(--hue-3-border)", fg: "var(--amber-12)" }; // a plan run in the Plan agent's amber (its agent hue)
const EVENT = { bg: "oklch(0.9 0 0)", fg: INK }; // a step that is no run (ticketed, a review, the MR): it spends nothing

function fillOf(step: Step): { bg: string; fg: string } {
  if (step.kind !== "run") return EVENT;
  if (decides(step.turn.run)) return RESOLVER;
  return step.turn.run.agent === "plan" ? PLAN : RUN;
}

function IconOf({ step }: { step: Step }) {
  const cls = "size-3.5 shrink-0";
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

/** How long ago the step happened, and what a run spent, under its badge (the exact time on hover). */
function StepMeta({ step, now }: { step: Step; now: number }) {
  const { at } = step;
  return (
    <span className="text-muted-foreground flex items-center gap-1.5 font-mono text-[11px] leading-none">
      <time data-testid="step-time" dateTime={at ?? undefined} title={at ? formatTime(at) : undefined}>
        {formatAgo(at, now)}
      </time>
      {step.kind === "run" && (
        <span data-testid="step-cost" className="text-foreground font-semibold">
          {formatUsd(String(step.turn.cost))}
        </span>
      )}
    </span>
  );
}

/** A step as a badge in its fill (runs green, Plan amber, the resolver pink, events grey): its icon, name and,
 * for a run, its outcome as a dot. */
function Badge(props: { step: Step; selected: boolean; now: number; onClick: () => void }) {
  const { step, selected } = props;
  const said = step.kind === "run" ? step.turn.outcome.text : step.headline;
  return (
    <button
      type="button"
      aria-pressed={selected}
      aria-label={`${step.title} ${said}`}
      title={hover(step)}
      onClick={props.onClick}
      className="group flex flex-col items-center gap-1 text-center"
    >
      <span
        data-testid="turn-badge"
        style={{ backgroundColor: fillOf(step).bg, color: fillOf(step).fg }}
        className={cn(
          "flex items-center gap-1.5 rounded-full px-2.5 text-xs leading-7 font-medium whitespace-nowrap transition group-hover:brightness-95",
          selected && "ring-foreground ring-offset-background ring-2 ring-offset-1",
        )}
      >
        <IconOf step={step} />
        {step.title}
        {step.kind === "run" && (
          <span
            aria-hidden
            className={cn(
              "size-2 shrink-0 rounded-full",
              TONE_SOLID[step.tone],
              step.tone === "progress" && "motion-safe:animate-pulse",
            )}
          />
        )}
      </span>
      <StepMeta step={step} now={props.now} />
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
      <ol aria-label="steps in order" className="flex flex-wrap items-start gap-x-1.5 gap-y-3">
        {list.map((s, i) => (
          <li key={s.key} className="flex items-start gap-1.5">
            {i > 0 && <ArrowRight aria-hidden className="text-muted-foreground mt-2 size-3" />}
            <Badge step={s} selected={s === shown} now={now} onClick={() => setPicked(s.key)} />
          </li>
        ))}
      </ol>
      {shown && <StepPanel key={shown.key} project={project} detail={detail} step={shown} now={now} />}
    </section>
  );
}
