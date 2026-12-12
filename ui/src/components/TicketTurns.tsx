import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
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
import { TONE_SOLID, TONE_TEXT } from "@/lib/status";
import { formatSpan } from "@/lib/ticketHealth";
import { turns, type Turn } from "@/lib/turns";
import { cn } from "@/lib/utils";

const SHOWN = 8;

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
    <div data-testid="turn-detail" className="flex flex-col gap-3 pt-1 pb-4 pl-9">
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

function TurnRow({ turn, open, onToggle }: { turn: Turn; open: boolean; onToggle: () => void }) {
  return (
    <li className="border-border border-b last:border-b-0">
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="hover:bg-muted/60 flex w-full items-center gap-3 rounded-md px-1 py-2 text-left text-sm"
      >
        <ChevronRight
          aria-hidden
          className={cn("text-muted-foreground size-4 shrink-0 transition-transform", open && "rotate-90")}
        />
        <span className="text-muted-foreground w-6 shrink-0 font-mono text-xs">{turn.n}</span>
        <span className="w-28 shrink-0 font-semibold">{turn.title}</span>
        <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3">
          <Outcome turn={turn} />
          <Change turn={turn} />
        </span>
        <span className="hidden w-16 shrink-0 text-right font-mono text-xs @lg:inline">
          {turn.seconds === null ? "…" : formatSpan(turn.seconds)}
        </span>
        <span className="w-14 shrink-0 text-right font-mono text-xs font-semibold">
          {formatUsd(String(turn.cost))}
        </span>
        <span className="hidden w-12 shrink-0 text-right font-mono text-xs @lg:inline">
          {formatTokensShort(turn.tokens)}
        </span>
        <span className="text-muted-foreground hidden w-24 shrink-0 text-right font-mono text-xs @xl:inline">
          {formatShortTime(turn.run.created_at)}
        </span>
      </button>
      {open && <TurnDetail turn={turn} />}
    </li>
  );
}

/** Which turns are open; `first` starts open. */
function useToggleSet(first: string | undefined): [Set<string>, (id: string) => void] {
  const [opened, setOpened] = useState<Set<string>>(() => new Set(first ? [first] : []));
  const toggle = (id: string) =>
    setOpened((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  return [opened, toggle];
}

/** Every run on the ticket as a numbered turn, newest first; a turn opens to say why it ran, what it did and
 * how it ended. The newest turn starts open. */
export function TicketTurns({ project, detail }: { project: string; detail: TicketDetail }) {
  const audits = useResolverAudit(project, detail.ticket.id);
  const list = turns(detail.runs, detail.moves, Array.isArray(audits.data) ? audits.data : []).reverse();
  const [opened, toggle] = useToggleSet(list[0]?.run.id);
  const [all, setAll] = useState(false);
  if (list.length === 0)
    return (
      <section aria-label="turns">
        <h3 className="text-sm font-semibold">Turns</h3>
        <p className="text-muted-foreground text-sm">No runs yet.</p>
      </section>
    );
  const shown = all ? list : list.slice(0, SHOWN);
  return (
    <section aria-label="turns" className="@container flex flex-col gap-1">
      <h3 className="text-sm font-semibold">
        Turns <span className="text-muted-foreground font-normal">· {list.length}, newest first</span>
      </h3>
      <ol>
        {shown.map((t) => (
          <TurnRow key={t.run.id} turn={t} open={opened.has(t.run.id)} onToggle={() => toggle(t.run.id)} />
        ))}
      </ol>
      {list.length > SHOWN && (
        <button
          type="button"
          className="text-muted-foreground hover:text-foreground w-fit text-xs"
          onClick={() => setAll((a) => !a)}
        >
          {all ? "Show fewer" : `Show all ${list.length}`}
        </button>
      )}
    </section>
  );
}
