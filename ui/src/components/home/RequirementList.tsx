import { StatusBadge } from "@/components/StatusBadge";
import { percent, type RequirementProgress } from "@/lib/dashboard";
import { formatUsd } from "@/lib/format";
import { HUE_SOFT, requirementHue } from "@/lib/hues";
import { cn } from "@/lib/utils";

function Row({ rq }: { rq: RequirementProgress }) {
  const share = percent(rq.done, rq.total);
  return (
    <li data-testid={`rq-${rq.requirement}`} className="flex flex-col gap-1.5 py-2.5 first:pt-0 last:pb-0">
      <div className="flex items-center gap-2 text-sm">
        <span
          className={cn(
            "rounded-md px-1.5 font-mono text-xs leading-5",
            HUE_SOFT[requirementHue(rq.requirement)],
          )}
        >
          {rq.requirement}
        </span>
        <span className="min-w-0 flex-1 truncate">{rq.title || "Untitled"}</span>
        <StatusBadge kind="requirement" status={rq.status} />
        <span data-field="cost" className="w-16 text-right font-mono font-semibold tabular-nums">
          {formatUsd(rq.cost)}
        </span>
      </div>
      <div className="flex items-center gap-2">
        <div className="bg-muted h-1.5 flex-1 overflow-hidden rounded-full">
          <div className="bg-tone-success-solid h-full rounded-full" style={{ width: `${share}%` }} />
        </div>
        <span data-field="progress" className="text-muted-foreground w-24 text-right text-xs tabular-nums">
          {rq.done}/{rq.total} tickets done
        </span>
      </div>
    </li>
  );
}

/** Each requirement document: status, cost so far and how many of its tickets are done. */
export function RequirementList({ rows }: { rows: RequirementProgress[] }) {
  if (rows.length === 0)
    return <p className="text-muted-foreground text-sm">No requirement documents yet.</p>;
  return (
    <ul className="flex flex-col divide-y divide-border">
      {rows.map((rq) => (
        <Row key={rq.requirement} rq={rq} />
      ))}
    </ul>
  );
}
