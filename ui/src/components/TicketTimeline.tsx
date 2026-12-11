import { ArrowRight, Check, GitPullRequest, LoaderCircle, Undo2, X } from "lucide-react";
import { useState } from "react";

import type { MrLogEntry, Run, TicketDetail, TicketMove } from "@/api/types";
import { movedBack } from "@/components/TicketMoves";
import { Button } from "@/components/ui/button";
import { formatShortTime, formatUsd, statusLabel } from "@/lib/format";
import { agentHue, HUE_SOFT, HUE_SOLID } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";

const SHOWN = 6;

type Entry =
  | { kind: "run"; at: string; run: Run; moves: TicketMove[] }
  | { kind: "move"; at: string; move: TicketMove }
  | { kind: "mr"; at: string; entry: MrLogEntry };

/** Runs (with the moves each made), other moves and MR checks, newest first. */
export function timeline(d: TicketDetail): Entry[] {
  const runIds = new Set(d.runs.map((r) => r.id));
  const entries: Entry[] = [
    ...d.runs.map((run) => ({
      kind: "run" as const,
      at: run.created_at,
      run,
      moves: d.moves.filter((m) => m.run_id === run.id).reverse(),
    })),
    ...d.moves
      .filter((m) => !m.run_id || !runIds.has(m.run_id))
      .map((move) => ({ kind: "move" as const, at: move.at, move })),
    ...d.merge_log.map((entry) => ({ kind: "mr" as const, at: entry.at, entry })),
  ];
  return entries.sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
}

const cap = (s: string) => `${s[0]!.toUpperCase()}${s.slice(1)}`;

function runName(run: Run): string {
  return run.attempt && run.attempt > 1 ? `${cap(run.agent)} #${run.attempt}` : cap(run.agent);
}

function Outcome({ run }: { run: Run }) {
  if (run.status === "succeeded")
    return <Check aria-label="succeeded" className="text-tone-success-fg size-3.5" />;
  if (run.status === "running" || run.status === "queued")
    return (
      <LoaderCircle
        aria-label={run.status}
        className="text-tone-progress-fg size-3.5 motion-safe:animate-spin"
      />
    );
  return <X aria-label={run.status} className="text-tone-danger-fg size-3.5" />;
}

/** The loop at a glance: each run as a colored step, oldest first; ↩ where a move sent the ticket back. */
function Strip({ detail }: { detail: TicketDetail }) {
  const runs = [...detail.runs].reverse();
  if (runs.length === 0) return null;
  const back = new Set(detail.moves.filter(movedBack).map((m) => m.run_id));
  return (
    <ol aria-label="runs in order" className="flex flex-wrap items-center gap-1.5">
      {runs.map((run, i) => (
        <li key={run.id} className="flex items-center gap-1.5">
          {i > 0 && <ArrowRight aria-hidden className="text-muted-foreground size-3" />}
          <span
            title={`${runName(run)} · ${run.status} · ${formatUsd(run.cost ?? "0")}`}
            className={cn(
              "flex items-center gap-1 rounded-full px-2 text-xs leading-6 font-medium",
              HUE_SOFT[agentHue(run.agent)],
              run.status === "failed" && "ring-tone-danger-solid ring-2",
            )}
          >
            <AgentIcon agent={run.agent} className="size-3" />
            {runName(run)}
            <Outcome run={run} />
          </span>
          {back.has(run.id) && <Undo2 aria-label="sent back" className="text-tone-warning-fg size-3.5" />}
        </li>
      ))}
    </ol>
  );
}

function MoveLine({ move }: { move: TicketMove }) {
  const back = movedBack(move);
  return (
    <span
      data-field="timeline-move"
      className={cn(
        "flex flex-wrap items-baseline gap-x-1.5 rounded-md px-2 py-1 text-xs",
        back ? "bg-tone-warning-bg text-tone-warning-fg" : "bg-muted",
      )}
    >
      {back ? (
        <Undo2 aria-hidden className="size-3 self-center" />
      ) : (
        <ArrowRight aria-hidden className="size-3 self-center" />
      )}
      <span className="font-semibold">
        {statusLabel(move.from_status)} → {statusLabel(move.to_status)}
      </span>
      <span>{move.reason}</span>
    </span>
  );
}

function Dot({ className, children }: { className: string; children: React.ReactNode }) {
  return (
    <span
      aria-hidden
      className={cn("flex size-7 shrink-0 items-center justify-center rounded-full", className)}
    >
      {children}
    </span>
  );
}

function Time({ at }: { at: string }) {
  return <span className="text-muted-foreground ml-auto font-mono text-xs">{formatShortTime(at)}</span>;
}

function Line(props: {
  dot: React.ReactNode;
  dotClass: string;
  head: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <li className="flex gap-3">
      <Dot className={props.dotClass}>{props.dot}</Dot>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="flex items-center gap-2 text-sm">{props.head}</span>
        {props.children}
      </div>
    </li>
  );
}

function RunEntry({ entry }: { entry: Extract<Entry, { kind: "run" }> }) {
  const { run } = entry;
  const head = (
    <>
      <span className="font-semibold">{runName(run)}</span>
      <Outcome run={run} />
      <span className="text-muted-foreground font-mono text-xs">{formatUsd(run.cost ?? "0")}</span>
      <Time at={entry.at} />
    </>
  );
  return (
    <Line
      dotClass={cn(HUE_SOLID[agentHue(run.agent)], "text-white")}
      dot={<AgentIcon agent={run.agent} className="size-3.5" />}
      head={head}
    >
      {run.error && <span className="text-tone-danger-fg text-xs break-words">{run.error}</span>}
      {entry.moves.map((m, i) => (
        <MoveLine key={`${m.at}-${i}`} move={m} />
      ))}
    </Line>
  );
}

function MoveEntry({ move, at }: { move: TicketMove; at: string }) {
  const back = movedBack(move);
  const head = (
    <>
      <span className="font-semibold">{move.by === "limo" ? "Limo" : move.by}</span>
      <Time at={at} />
    </>
  );
  return (
    <Line
      dotClass={back ? "bg-tone-warning-solid text-white" : "bg-muted text-muted-foreground"}
      dot={back ? <Undo2 className="size-3.5" /> : <ArrowRight className="size-3.5" />}
      head={head}
    >
      <MoveLine move={move} />
    </Line>
  );
}

function MrEntry({ entry: e }: { entry: MrLogEntry }) {
  const head = (
    <>
      <span className="font-semibold">MR #{e.number}</span>
      {e.tries > 1 && <span className="text-muted-foreground text-xs">{e.tries} checks</span>}
      <Time at={e.at} />
    </>
  );
  return (
    <Line
      dotClass="bg-tone-progress-bg text-tone-progress-fg"
      dot={<GitPullRequest className="size-3.5" />}
      head={head}
    >
      <span className="text-muted-foreground text-xs break-words">{e.text}</span>
    </Line>
  );
}

function Row({ entry }: { entry: Entry }) {
  if (entry.kind === "run") return <RunEntry entry={entry} />;
  if (entry.kind === "move") return <MoveEntry move={entry.move} at={entry.at} />;
  return <MrEntry entry={entry.entry} />;
}

/** Back and forth: the runs as a strip of colored steps, then every run, move and MR check, newest first
 * (the latest few; Show all for the rest). Moves that sent the ticket back stand out. */
export function TicketTimeline({ detail }: { detail: TicketDetail }) {
  const [all, setAll] = useState(false);
  const entries = timeline(detail);
  if (entries.length === 0) return null;
  const shown = all ? entries : entries.slice(0, SHOWN);
  const backs = detail.moves.filter(movedBack).length;
  return (
    <section
      aria-label="back and forth"
      className="flex flex-col gap-3 rounded-2xl p-4 shadow-xs ring-1 ring-border"
    >
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        Back and forth
        {backs > 0 && (
          <span className="bg-tone-warning-bg text-tone-warning-fg rounded-full px-2 text-xs leading-5">
            {backs} {backs === 1 ? "time" : "times"} sent back
          </span>
        )}
      </h3>
      <Strip detail={detail} />
      <ol className="flex flex-col gap-3">
        {shown.map((e, i) => (
          <Row key={`${e.kind}-${e.at}-${i}`} entry={e} />
        ))}
      </ol>
      {entries.length > SHOWN && (
        <Button size="sm" variant="ghost" className="w-fit" onClick={() => setAll((a) => !a)}>
          {all ? "Show fewer" : `Show all ${entries.length}`}
        </Button>
      )}
    </section>
  );
}
