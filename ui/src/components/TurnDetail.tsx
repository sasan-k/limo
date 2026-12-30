import { useQuery } from "@tanstack/react-query";

import { getJson, getText } from "@/api/client";
import type { RunActivityView } from "@/api/types";
import { Fold } from "@/components/Fold";
import { Proof } from "@/components/Proof";
import { RichText } from "@/components/RichText";
import { RunLive } from "@/components/RunActivity";
import { RunGitState } from "@/components/RunGitState";
import { RunContext } from "@/components/RunContext";
import { StepList, StoryList } from "@/components/RunStory";
import { DocBody } from "@/components/TicketDocs";
import { formatTime, formatTokens, formatTokensShort, formatUsd, statusLabel } from "@/lib/format";
import { TONE_SOLID, TONE_TEXT } from "@/lib/status";
import { formatSpan } from "@/lib/ticketHealth";
import { reportParts } from "@/lib/report";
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
          shared by {(run.note ?? "").split(" ").filter(Boolean).length} tickets: an even share is in each
          one's cost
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

/** Inline `code` in a report line as code, the rest as text. */
function Inline({ text }: { text: string }) {
  return (
    <>
      {text.split(/(`[^`]+`)/).map((part, i) =>
        part.startsWith("`") && part.endsWith("`") && part.length > 1 ? (
          <code key={i} className="bg-muted rounded px-1 font-mono text-xs">
            {part.slice(1, -1)}
          </code>
        ) : (
          part
        ),
      )}
    </>
  );
}

/** A report section's lines as a plain list: `- ` bullets, indented by their nesting; `### ` lines bold. */
function ReportList({ text }: { text: string }) {
  const lines = text.split("\n").filter((l) => l.trim());
  return (
    <ul className="flex flex-col gap-0.5 text-sm">
      {lines.map((line, i) => {
        const depth = Math.floor((line.length - line.trimStart().length) / 2);
        const body = line.trim().replace(/^[-*] /, "");
        const heading = body.startsWith("### ");
        return (
          <li
            key={i}
            style={{ paddingLeft: `${depth * 1.25}rem` }}
            className={heading ? "mt-1 font-semibold" : undefined}
          >
            <Inline text={heading ? body.slice(4) : body} />
          </li>
        );
      })}
    </ul>
  );
}

/** A build's or verify's report, as the parts a person reads first: why it stopped, the quality gate, what
 * changed (build); the results and failures (verify). Nothing when the run wrote no report. */
function ReportParts({ run }: { run: Turn["run"] }) {
  const report = useQuery({
    queryKey: ["run-report", run.id],
    queryFn: () => getText(`/api/runs/${encodeURIComponent(run.id)}/report`),
    retry: false,
  });
  if (!report.data) return null;
  return (
    <>
      {reportParts(run.agent, report.data).map((p) => (
        <section key={p.title} aria-label={p.title.toLowerCase()} className="flex flex-col gap-1">
          <h4 className="text-xs font-semibold">{p.title}</h4>
          <ReportList text={p.text} />
        </section>
      ))}
    </>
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

/** A finished run that is no plan: how it ended, what its kind has to show, and its story. */
function RunDone({ project, ticket, turn }: { project: string; ticket: string; turn: Turn }) {
  const { run } = turn;
  const proof = run.agent === "qa" && run.status === "succeeded";
  return (
    <>
      <Result turn={turn} />
      {(run.agent === "build" || run.agent === "verify") && <ReportParts run={run} />}
      {proof && <Proof project={project} ticket={ticket} round={/\d+/.exec(run.args ?? "")?.[0]} />}
      <RunGitState run={run} />
      <WhatHappened runId={run.id} />
    </>
  );
}

/** A run step opened under its headline. Under way: what it is doing right now (live, every 5 s). Done:
 * how it ended and what it did, its plan steps and story; More details opens the rest. */
export function TurnDetail({ project, ticket, turn }: { project: string; ticket: string; turn: Turn }) {
  const { run } = turn;
  const live = run.status === "running" || run.status === "queued";
  const Done = run.agent === "plan" ? PlanDone : RunDone;
  return (
    <>
      {live ? <RunLive runId={run.id} live /> : <Done project={project} ticket={ticket} turn={turn} />}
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
