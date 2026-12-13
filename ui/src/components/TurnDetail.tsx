import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { RunActivityView } from "@/api/types";
import { Fold } from "@/components/Fold";
import { RichText } from "@/components/RichText";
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

/** A build's plan steps and its story, loaded when the turn opens. */
function Steps({ runId, live }: { runId: string; live: boolean }) {
  const view = useQuery({
    queryKey: ["run-activity", runId],
    queryFn: () => getJson<RunActivityView>(`/api/runs/${encodeURIComponent(runId)}/activity`),
    refetchInterval: live ? 5000 : false,
    retry: false,
  });
  if (!view.data) return null;
  const { steps, story } = view.data;
  if (steps.length === 0 && story.length === 0) return null;
  return (
    <>
      {steps.length > 0 && (
        <>
          <Label>Steps</Label>
          <dd>
            <StepList steps={steps} />
          </dd>
        </>
      )}
      {story.length > 0 && (
        <details className="col-span-2">
          <summary className="text-muted-foreground hover:text-foreground cursor-pointer text-xs">
            Step by step ({story.length})
          </summary>
          <div className="mt-2">
            <StoryList items={story} />
          </div>
        </details>
      )}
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
      <span className="font-mono">{run.model}</span>
      <span>{formatTime(run.created_at)}</span>
    </p>
  );
}

/** A run step opened under its headline: why it ran, what it did, how it ended, its numbers; then what to
 * dig into for its kind (a plan's plan, a build's steps, a fix pass's comments, the resolver's reasoning), its
 * full report and context. */
export function TurnDetail({ project, ticket, turn }: { project: string; ticket: string; turn: Turn }) {
  const { run } = turn;
  const live = run.status === "running" || run.status === "queued";
  return (
    <>
      <dl className="grid grid-cols-[6.5rem_1fr] gap-x-3 gap-y-2 text-sm">
        <Label>Why</Label>
        <dd className="flex flex-col gap-1">
          <span>{turn.why}</span>
          {turn.quote && <q className="text-muted-foreground line-clamp-3 text-xs">{turn.quote}</q>}
        </dd>
        {turn.summary && (
          <>
            <Label>What it did</Label>
            <dd>
              <RichText text={turn.summary} className="text-sm" />
            </dd>
          </>
        )}
        <Label>Outcome</Label>
        <dd className="flex flex-col gap-1">
          <span className="flex flex-wrap items-center gap-x-3">
            <Outcome turn={turn} />
            <Change turn={turn} />
          </span>
          {run.error && <span className="text-tone-danger-fg text-xs break-words">{run.error}</span>}
        </dd>
        {run.agent === "build" && <Steps runId={run.id} live={live} />}
      </dl>
      <Numbers turn={turn} />
      <Deeper project={project} ticket={ticket} turn={turn} />
      <Report run={run} />
    </>
  );
}

/** What to open for the run's kind, each folded. */
function Deeper({ project, ticket, turn }: { project: string; ticket: string; turn: Turn }) {
  const { run, audit } = turn;
  return (
    <>
      {run.agent === "plan" && (
        <Fold label="plan" title="The plan" lazy>
          <DocBody project={project} id={ticket} pick="plan" />
        </Fold>
      )}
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
