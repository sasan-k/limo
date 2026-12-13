import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { useState } from "react";

import { getJson } from "@/api/client";
import { useResolverAudit } from "@/api/resolver";
import type { RunActivityView, TicketDetail } from "@/api/types";
import { RichText } from "@/components/RichText";
import { RunContext } from "@/components/RunContext";
import { StepList, StoryList } from "@/components/RunStory";
import {
  formatShortTime,
  formatTime,
  formatTokens,
  formatTokensShort,
  formatUsd,
  statusLabel,
} from "@/lib/format";
import { AgentIcon } from "@/lib/icons";
import { TONE_SOLID, TONE_TEXT } from "@/lib/status";
import { formatSpan } from "@/lib/ticketHealth";
import { turns, type Turn } from "@/lib/turns";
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

/** One turn opened: why it ran, what it did, how it ended, its numbers; the full report on demand. */
function TurnDetail({ turn }: { turn: Turn }) {
  const { run } = turn;
  const live = run.status === "running" || run.status === "queued";
  return (
    <div data-testid="turn-detail" className="flex flex-col gap-3 rounded-xl border border-border p-4">
      <h4 className="flex flex-wrap items-center gap-x-3 text-sm font-semibold">
        <span>
          {turn.title} <span className="text-muted-foreground font-mono text-xs font-normal">#{turn.n}</span>
        </span>
        <span className="text-muted-foreground text-xs font-normal">{formatShortTime(run.created_at)}</span>
      </h4>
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
      <Report run={run} />
    </div>
  );
}

/** The run's whole report and what filled its context, each folded. */
function Report({ run }: { run: Turn["run"] }) {
  return (
    <div className="flex flex-wrap gap-4">
      {run.output && (
        <details className="w-full">
          <summary className="text-muted-foreground hover:text-foreground cursor-pointer text-xs">
            Full report
          </summary>
          <RichText
            text={run.output}
            className="bg-muted mt-2 max-h-96 overflow-auto rounded-md p-3 text-xs"
          />
        </details>
      )}
      <RunContext runId={run.id} />
    </div>
  );
}

const FEW = 50_000; // tokens: at or under, full green
const MANY = 3_000_000; // at or over, full yellow

/** A turn's fill by the tokens it spent, on a log scale the same for every ticket: green at 50k or less,
 * shading to yellow at 3M or more. */
export function tokenShade(tokens: number): string {
  const share = Math.min(Math.max(Math.log(tokens / FEW) / Math.log(MANY / FEW), 0), 1) || 0;
  return `oklch(0.84 0.16 ${Math.round(145 - share * 50)})`;
}

function Chip(props: { turn: Turn; selected: boolean; onClick: () => void }) {
  const { turn, selected } = props;
  const { tone, text } = turn.outcome;
  return (
    <button
      type="button"
      aria-pressed={selected}
      aria-label={`${turn.title} ${text}`}
      title={`${turn.title} · ${text} · ${formatTokens(turn.tokens)} tokens · ${formatUsd(String(turn.cost))}`}
      onClick={props.onClick}
      className="group flex w-16 flex-col items-center gap-1 text-center"
    >
      <span
        data-testid="turn-circle"
        style={{ backgroundColor: tokenShade(turn.tokens) }}
        className={cn(
          "relative flex size-9 items-center justify-center rounded-full border-2 border-black text-black/80 transition group-hover:brightness-95",
          tone === "danger" && "ring-tone-danger-solid ring-offset-background ring-2 ring-offset-2",
          selected && "ring-foreground ring-offset-background ring-2 ring-offset-2",
        )}
      >
        <AgentIcon agent={turn.run.agent} className="size-4" />
        <span
          aria-hidden
          className={cn(
            "ring-background absolute -top-0.5 -right-0.5 size-2.5 rounded-full ring-2",
            TONE_SOLID[tone],
            tone === "progress" && "motion-safe:animate-pulse",
          )}
        />
      </span>
      <span className={cn("text-[11px] leading-tight", selected ? "font-semibold" : "text-muted-foreground")}>
        {turn.title}
      </span>
    </button>
  );
}

/** Every run on the ticket as a step in a flow, oldest first; pressing a step shows what happened in it below
 * (why it ran, what it did, how it ended). The latest step starts selected. */
export function TicketTurns({ project, detail }: { project: string; detail: TicketDetail }) {
  const audits = useResolverAudit(project, detail.ticket.id);
  const list = turns(detail.runs, detail.moves, Array.isArray(audits.data) ? audits.data : []);
  const [picked, setPicked] = useState<string | null>(null);
  const shown = list.find((t) => t.run.id === picked) ?? list.at(-1);
  return (
    <section aria-label="turns" className="flex flex-col gap-3">
      <h3 className="text-sm font-semibold">
        Turns <span className="text-muted-foreground font-normal">· {list.length}</span>
      </h3>
      {list.length === 0 ? (
        <p className="text-muted-foreground text-sm">No runs yet.</p>
      ) : (
        <ol aria-label="steps in order" className="flex flex-wrap items-start gap-y-3">
          {list.map((t, i) => (
            <li key={t.run.id} className="flex items-start">
              {i > 0 && <ArrowRight aria-hidden className="text-muted-foreground mt-3 size-3" />}
              <Chip turn={t} selected={t === shown} onClick={() => setPicked(t.run.id)} />
            </li>
          ))}
        </ol>
      )}
      {shown && <TurnDetail key={shown.run.id} turn={shown} />}
    </section>
  );
}
