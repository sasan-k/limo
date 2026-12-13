import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { RunActivityView } from "@/api/types";
import { Fold } from "@/components/Fold";
import { RichText } from "@/components/RichText";
import { RunLive } from "@/components/RunActivity";
import { RunContext } from "@/components/RunContext";
import { StepList, StoryList } from "@/components/RunStory";
import { DocBody } from "@/components/TicketDocs";
import { formatTime, formatTokens, formatTokensShort, formatUsd, statusLabel } from "@/lib/format";
import { TONE_SOLID, TONE_TEXT } from "@/lib/status";
import { formatSpan } from "@/lib/ticketHealth";
import { reviewRound, type Turn } from "@/lib/turns";
import { cn } from "@/lib/utils";

function Outcome({ turn }: { turn: Turn }) {
  const { tone, text } = turn.outcome;
  return (
    <span data-field="turn-outcome" className={cn("flex items-center gap-1.5", TONE_TEXT[tone])}>
      <span
        aria-hidden
        className={cn(
          "size-2 shrink-0 rounded-full",
          TONE_SOLID[tone],
          tone === "progress" && "motion-safe:animate-pulse",
        )}
      />
      {text}
    </span>
  );
}

function Change({ turn }: { turn: Turn }) {
  if (!turn.change) return null;
  return (
    <span className="text-muted-foreground">
      {statusLabel(turn.change.from)} → {statusLabel(turn.change.to)}
    </span>
  );
}

function Label({ children }: { children: string }) {
  return <dt className="text-muted-foreground pt-px text-xs font-medium">{children}</dt>;
}

/** What a finished run did, from its activity (kept in memory by the engine): its plan steps and how far it
 * got, and its story in plain words. Nothing when the engine no longer has it. */
function WhatHappened({ runId }: { runId: string }) {
  const view = useQuery({
    queryKey: ["run-activity", runId],
    queryFn: () => getJson<RunActivityView>(`/api/runs/${encodeURIComponent(runId)}/activity`),
    retry: false,
  });
  if (!view.data) return null;
  const { steps, story } = view.data;
  return (
    <>
      {steps.length > 0 && <StepList steps={steps} />}
      {story.length > 0 && <StoryList items={story} />}
    </>
  );
}

function Numbers({ turn }: { turn: Turn }) {
  const { run } = turn;
  return (
    <p className="text-muted-foreground flex flex-wrap gap-x-4 gap-y-1 text-xs">
      <span>
        <b className="text-foreground font-mono text-sm">{formatUsd(String(turn.cost))}</b>
      </span>
      <span title={formatTokens(turn.tokens)}>
        <b className="text-foreground font-mono text-sm">{formatTokensShort(turn.tokens)}</b> tokens
      </span>
      <span>{turn.seconds === null ? "still running" : `took ${formatSpan(turn.seconds)}`}</span>
      {run.tool_calls != null && <span>{run.tool_calls} tool calls</span>}
      {run.args === "batch" && (
        <span>
          shared by {(run.note ?? "").split(" ").filter(Boolean).length} tickets: not in this ticket's cost
        </span>
      )}
      <span className="font-mono">{run.model}</span>
      <span>{formatTime(run.created_at)}</span>
    </p>
  );
}

function Result({ turn }: { turn: Turn }) {
  const { run } = turn;
  return (
    <div className="flex flex-col gap-1 text-sm">
      <span className="flex flex-wrap items-center gap-x-3">
        <Outcome turn={turn} />
        <Change turn={turn} />
      </span>
      {run.error && <span className="text-tone-danger-fg text-xs break-words">{run.error}</span>}
      {turn.summary && <RichText text={turn.summary} className="text-sm" />}
    </div>
  );
}

/** Why it ran, its numbers, what to open for its kind, its full report and context: all under More details. */
function MoreDetails({ turn }: { turn: Turn }) {
  return (
    <Fold label="more details" title="More details">
      <dl className="grid grid-cols-[6.5rem_1fr] gap-x-3 gap-y-2 text-sm">
        <Label>Why</Label>
        <dd className="flex flex-col gap-1">
          <span>{turn.why}</span>
          {turn.quote && <q className="text-muted-foreground line-clamp-3 text-xs">{turn.quote}</q>}
        </dd>
      </dl>
      <Numbers turn={turn} />
      <Deeper turn={turn} />
      <Report run={turn.run} />
    </Fold>
  );
}

/** A finished plan opened: when it was done and how long it took, then the plan itself. */
function PlanDone({ project, ticket, turn }: { project: string; ticket: string; turn: Turn }) {
  const { run } = turn;
  return (
    <>
      <p className="text-muted-foreground text-sm">
        Done {formatTime(run.finished_at ?? run.created_at)}
        {turn.seconds !== null && ` · took ${formatSpan(turn.seconds)}`}
      </p>
      <section aria-label="plan">
        <DocBody project={project} id={ticket} pick="plan" />
      </section>
    </>
  );
}

/** A run step opened under its headline. Under way: what it is doing right now (live, every 5 s). Done:
 * how it ended and what it did, its plan steps and story; More details opens the rest. */
export function TurnDetail({ project, ticket, turn }: { project: string; ticket: string; turn: Turn }) {
  const { run } = turn;
  const live = run.status === "running" || run.status === "queued";
  return (
    <>
      {live && <RunLive runId={run.id} live />}
      {!live && run.agent === "plan" && <PlanDone project={project} ticket={ticket} turn={turn} />}
      {!live && run.agent !== "plan" && (
        <>
          <Result turn={turn} />
          <WhatHappened runId={run.id} />
        </>
      )}
      <MoreDetails turn={turn} />
    </>
  );
}

/** What to open for the run's kind, each folded. */
function Deeper({ turn }: { turn: Turn }) {
  const { run, audit } = turn;
  return (
    <>
      {reviewRound(run) && run.note && (
        <Fold label="comments it took" title="The comments it took">
          <RichText text={run.note} className="text-sm" />
        </Fold>
      )}
      {run.agent === "resolver" && audit?.reasoning && (
        <Fold label="reasoning" title="Its reasoning">
          <RichText text={audit.reasoning} className="text-sm" />
        </Fold>
      )}
    </>
  );
}

/** The run's whole report and what filled its context, each folded. */
function Report({ run }: { run: Turn["run"] }) {
  return (
    <div className="flex flex-col gap-3">
      {run.output && (
        <Fold label="full report" title="Full report" lazy>
          <RichText text={run.output} className="bg-muted max-h-96 overflow-auto rounded-md p-3 text-xs" />
        </Fold>
      )}
      <RunContext runId={run.id} />
    </div>
  );
}
