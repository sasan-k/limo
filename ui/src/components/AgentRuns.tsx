import { useQuery } from "@tanstack/react-query";
import { History } from "lucide-react";

import { getJson } from "@/api/client";
import type { RecentRun } from "@/api/types";
import { EmptyState, ErrorNote, Loading } from "@/components/Notice";
import { StatusBadge } from "@/components/StatusBadge";
import { agentName } from "@/lib/agentName";
import { formatShortTime, formatTime, formatUsd } from "@/lib/format";
import { agentHue, HUE_SOFT } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";

const HEAD = "px-3 py-2 text-xs font-medium tracking-wide text-muted-foreground uppercase";

function AgentChip({ agent }: { agent: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize",
        HUE_SOFT[agentHue(agent)],
      )}
    >
      <AgentIcon agent={agent} className="size-3.5" />
      {agentName(agent)}
    </span>
  );
}

function Row({ run }: { run: RecentRun }) {
  const subject = run.ticket ?? run.requirement ?? "—";
  return (
    <tr data-testid={`agent-run-${run.id}`} className="border-border border-t">
      <td
        className="text-muted-foreground px-3 py-2 font-mono text-xs tabular-nums"
        title={formatTime(run.started_at)}
      >
        {formatShortTime(run.started_at)}
      </td>
      <td className="px-3 py-2">
        <AgentChip agent={run.agent} />
      </td>
      <td className="px-3 py-2 font-mono text-xs" title={run.project}>
        {subject}
        {run.attempt > 1 && run.agent !== "resolver" && (
          <span className="text-muted-foreground"> · try {run.attempt}</span>
        )}
      </td>
      <td className="max-w-[22rem] px-3 py-2" title={run.result}>
        <span className="inline-flex max-w-full [&>span]:truncate">
          <StatusBadge kind="outcome" status={run.outcome} label={run.result} field="result" />
        </span>
      </td>
      <td className="px-3 py-2 text-right font-mono text-sm tabular-nums">{formatUsd(run.cost)}</td>
    </tr>
  );
}

/** Every agent run, newest first: when, which agent, on which ticket, what came of it and what it cost. */
export function AgentRuns() {
  const runs = useQuery({
    queryKey: ["agent-runs"],
    queryFn: () => getJson<RecentRun[]>("/api/agent-runs?limit=100"),
  });
  let body;
  if (runs.isPending) body = <Loading label="Loading runs" />;
  else if (runs.isError)
    body = <ErrorNote message="Could not load runs." onRetry={() => void runs.refetch()} />;
  else if (runs.data.length === 0) body = <EmptyState icon={History}>No agent has run yet.</EmptyState>;
  else
    body = (
      <div className="bg-card overflow-x-auto rounded-lg shadow-xs">
        <table className="w-full text-left text-sm">
          <thead>
            <tr>
              <th className={HEAD}>Started</th>
              <th className={HEAD}>Agent</th>
              <th className={HEAD}>Ticket</th>
              <th className={HEAD}>Result</th>
              <th className={cn(HEAD, "text-right")}>Cost</th>
            </tr>
          </thead>
          <tbody>
            {runs.data.map((run) => (
              <Row key={run.id} run={run} />
            ))}
          </tbody>
        </table>
      </div>
    );
  return (
    <section aria-label="agent runs" className="flex flex-col gap-3">
      <h2 className="text-sm font-semibold">Runs</h2>
      {body}
    </section>
  );
}
