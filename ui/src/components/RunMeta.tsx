import type { Run } from "@/api/types";
import { StatusBadge } from "@/components/StatusBadge";
import { formatTime, formatTokens, formatUsd, totalTokens } from "@/lib/format";

/** One run's status badge, start time, tokens, tool calls, cost and model on one line. */
export function RunMeta({ run }: { run: Run }) {
  return (
    <div className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
      <StatusBadge kind="run" status={run.status} />
      <span className="font-mono">{formatTime(run.created_at)}</span>
      <span data-field="tokens" className="font-mono tabular-nums">
        {formatTokens(totalTokens(run))}
      </span>
      {run.tool_calls != null && (
        <span data-field="tool-calls" className="font-mono tabular-nums">
          {run.tool_calls} tool calls
        </span>
      )}
      <span data-field="cost" className="font-mono tabular-nums">
        {formatUsd(run.cost ?? "0")}
      </span>
      <span className="font-mono">{run.model}</span>
    </div>
  );
}
