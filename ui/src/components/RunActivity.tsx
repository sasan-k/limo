import { useQuery } from "@tanstack/react-query";
import { Activity, Hourglass, RefreshCw } from "lucide-react";
import { useState } from "react";

import { getJson } from "@/api/client";
import type { Run, RunActivityView } from "@/api/types";
import { Fold } from "@/components/Fold";
import { ErrorNote, Notice } from "@/components/Notice";
import { StepList, StoryList } from "@/components/RunStory";
import { Button } from "@/components/ui/button";
import { formatShortTime } from "@/lib/format";
import { cn } from "@/lib/utils";

const POLL_MS = 5000;
const QUIET_S = 300; // no agent event for this long: say so
const CELL = "px-2 py-1 text-left align-top font-normal";

/** Seconds between two ISO times (never negative). */
function since(from: string, now: string): number {
  return Math.max(0, Math.round((Date.parse(now) - Date.parse(from)) / 1000));
}

/** 42 s, 7m 12s, 1h 03m. */
function elapsed(seconds: number): string {
  if (seconds < 60) return `${seconds} s`;
  const m = Math.floor(seconds / 60);
  if (m < 60) return `${m}m ${String(seconds % 60).padStart(2, "0")}s`;
  return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
}

const KIND_TONE: Record<string, string> = {
  calls: "bg-hue-4-bg text-hue-4-fg",
  says: "bg-hue-2-bg text-hue-2-fg",
  thinks: "bg-hue-6-bg text-hue-6-fg",
  error: "bg-tone-danger-bg text-tone-danger-fg",
};

function Summary({ view }: { view: RunActivityView }) {
  const { now } = view;
  const quiet = view.last_event_at ?? view.session_started_at;
  const quietS = quiet === null ? null : since(quiet, now);
  return (
    <p className="text-sm">
      Run {view.status} for {elapsed(since(view.created_at, now))}
      {view.session_started_at && <> · session open {elapsed(since(view.session_started_at, now))}</>}
      {quietS !== null && (
        <>
          {" · "}
          <span className={cn(quietS >= QUIET_S && "text-tone-warning-fg font-medium")}>
            last agent event {elapsed(quietS)} ago
          </span>
        </>
      )}
      <span className="text-muted-foreground">
        {" "}
        (a command is killed after {elapsed(view.command_timeout_s)}, a session after{" "}
        {elapsed(view.run_timeout_s)})
      </span>
    </p>
  );
}

function InFlight({ view }: { view: RunActivityView }) {
  if (view.in_flight.length === 0) return null;
  return (
    <section aria-label="in flight" className="flex flex-col gap-1">
      <h4 className="text-xs font-semibold">Running now</h4>
      <ul className="flex flex-col gap-1 font-mono text-xs">
        {view.in_flight.map((c) => {
          const s = since(c.started_at, view.now);
          return (
            <li key={`${c.name}-${c.started_at}`} className="flex items-start gap-2">
              <Hourglass aria-hidden className="mt-0.5 size-3.5 shrink-0" />
              <span className="break-all">
                {c.name} {c.target}
              </span>
              <span className={cn("shrink-0", s >= QUIET_S && "text-tone-warning-fg font-medium")}>
                {elapsed(s)}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Processes({ view }: { view: RunActivityView }) {
  if (view.processes.length === 0) return null;
  return (
    <table aria-label="processes" className="w-full text-xs">
      <caption className="text-left text-xs font-semibold">Processes</caption>
      <thead>
        <tr className="text-muted-foreground">
          <th className={CELL}>pid</th>
          <th className={CELL}>running</th>
          <th className={CELL}>command</th>
        </tr>
      </thead>
      <tbody className="font-mono">
        {view.processes.map((p) => (
          <tr key={p.pid} className="border-t border-border">
            <td className={CELL}>{p.pid}</td>
            <td className={cn(CELL, "whitespace-nowrap")}>{elapsed(p.elapsed_s)}</td>
            <td className={cn(CELL, "break-all")}>{p.command}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Events({ view }: { view: RunActivityView }) {
  if (view.events.length === 0) return null;
  return (
    <section aria-label="session events" className="flex flex-col gap-1">
      <h4 className="text-xs font-semibold">Latest session events</h4>
      <ol className="flex max-h-72 flex-col gap-1 overflow-y-auto text-xs">
        {view.events.map((e, i) => (
          <li key={`${e.at}-${i}`} className="flex items-start gap-2">
            <span className="text-muted-foreground shrink-0 font-mono">{formatShortTime(e.at).slice(6)}</span>
            <span className={cn("shrink-0 rounded-md px-1.5", KIND_TONE[e.kind] ?? "bg-muted")}>
              {e.kind}
            </span>
            <span className="break-words">{e.text}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

function LastCalls({ view }: { view: RunActivityView }) {
  if (view.last_calls.length === 0) return null;
  return (
    <table aria-label="last tool calls" className="w-full text-xs">
      <caption className="text-left text-xs font-semibold">Last finished tool calls</caption>
      <tbody className="font-mono">
        {view.last_calls.map((c) => (
          <tr key={`${c.seq}-${c.at}`} className="border-t border-border">
            <td className={cn(CELL, "text-muted-foreground whitespace-nowrap")}>
              {formatShortTime(c.at).slice(6)}
            </td>
            <td className={CELL}>{c.name}</td>
            <td className={cn(CELL, "break-all")}>{c.target}</td>
            <td className={cn(CELL, c.status !== "ok" && "text-tone-danger-fg")}>{c.status}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Why nothing is in flight: no live session (queued, between build windows), or the model's turn. */
function SessionNote({ view: v }: { view: RunActivityView }) {
  const live = v.session_started_at !== null;
  return (
    <>
      {!live && (v.status === "running" || v.status === "queued") && (
        <Notice tone="warning" icon={Hourglass}>
          <p>
            No agent session is open for this run right now: it is still queued, or between sessions (a build
            starts a fresh session per window of plan steps). Refresh in a few seconds.
          </p>
        </Notice>
      )}
      {live && v.in_flight.length === 0 && (
        <p className="text-muted-foreground text-xs">
          No tool call in flight: the model is working on its next turn.
        </p>
      )}
    </>
  );
}

function Panel({ runId, live }: { runId: string; live: boolean }) {
  const view = useQuery({
    queryKey: ["run-activity", runId],
    queryFn: () => getJson<RunActivityView>(`/api/runs/${encodeURIComponent(runId)}/activity`),
    refetchInterval: live ? POLL_MS : false,
  });
  if (view.isPending) return <p className="text-muted-foreground text-xs">Loading…</p>;
  if (view.isError) return <ErrorNote message={view.error.message} onRetry={() => void view.refetch()} />;
  const v = view.data;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-start justify-between gap-2">
        <Summary view={v} />
        <Button
          size="icon"
          variant="ghost"
          aria-label="Refresh"
          title="Refresh (also every 5 s)"
          onClick={() => void view.refetch()}
        >
          <RefreshCw aria-hidden className={view.isFetching ? "motion-safe:animate-spin" : undefined} />
        </Button>
      </div>
      <StepList steps={v.steps} />
      <InFlight view={v} />
      <StoryList items={v.story} />
      <Fold label="technical details" title="Technical details">
        <SessionNote view={v} />
        <Processes view={v} />
        <Events view={v} />
        <LastCalls view={v} />
      </Fold>
    </div>
  );
}

/** What is it doing?: for a ticket with a run under way, a live view of that run (refreshed every 5 s): a
 * build's plan steps and how far it got, the command running now, and its story in plain words (its
 * narration, messages and failed commands); the raw session events, processes and tool calls fold under
 * Technical details. With no run under way, What happened? shows the latest run's story (kept in memory). */
export function RunActivity({ runs }: { runs: Run[] }) {
  const [open, setOpen] = useState(false);
  const active = runs.find((r) => r.status === "running" || r.status === "queued");
  const run = active ?? runs[0];
  if (run === undefined) return null;
  return (
    <div className="flex flex-col gap-2">
      <Button
        size="sm"
        variant="outline"
        className="w-fit"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <Activity aria-hidden />
        {active ? "What is it doing?" : "What happened?"}
      </Button>
      {open && (
        <section
          aria-label={`activity of the ${run.agent} run`}
          className="rounded-md border border-border p-3"
        >
          <Panel runId={run.id} live={active !== undefined} />
        </section>
      )}
    </div>
  );
}
