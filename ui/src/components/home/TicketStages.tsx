import type { BoardTicket } from "@/api/types";
import { liveTickets, percent, stageCounts, type StageCount } from "@/lib/dashboard";
import { TONE_SOLID, TONE_TEXT } from "@/lib/status";
import { cn } from "@/lib/utils";

/** One bar, a segment per non-empty stage; each segment's title is its count. */
function StageBar({ stages, total }: { stages: StageCount[]; total: number }) {
  if (total === 0) return <div className="bg-muted h-3 rounded-full" />;
  return (
    <div aria-hidden className="flex h-3 gap-0.5 overflow-hidden rounded-full">
      {stages
        .filter((s) => s.count > 0)
        .map((s) => (
          <div
            key={s.key}
            title={`${s.label}: ${s.count}`}
            className={cn("h-full first:rounded-l-full last:rounded-r-full", TONE_SOLID[s.tone])}
            style={{ width: `${(s.count / total) * 100}%` }}
          />
        ))}
    </div>
  );
}

function StageCell({ stage, total }: { stage: StageCount; total: number }) {
  const Icon = stage.icon;
  return (
    <li data-testid={`stage-${stage.key}`} className="flex flex-col gap-0.5">
      <span className="text-muted-foreground flex items-center gap-1.5 text-xs">
        <Icon aria-hidden className={cn("size-3.5", TONE_TEXT[stage.tone])} />
        {stage.label}
      </span>
      <span className="text-2xl font-semibold tabular-nums">
        <span data-field="count">{stage.count}</span>
        <span className="text-muted-foreground ml-1.5 text-xs font-normal">
          {percent(stage.count, total)}%
        </span>
      </span>
    </li>
  );
}

/** Every ticket of the project by stage: one stacked bar, then each stage's count and share. */
export function TicketStages({ tickets }: { tickets: BoardTicket[] }) {
  const live = liveTickets(tickets);
  const stages = stageCounts(tickets);
  const abandoned = tickets.length - live.length;
  return (
    <div className="flex flex-col gap-4">
      <StageBar stages={stages} total={live.length} />
      <ul className="grid grid-cols-2 gap-4 sm:grid-cols-5">
        {stages.map((s) => (
          <StageCell key={s.key} stage={s} total={live.length} />
        ))}
      </ul>
      {abandoned > 0 && <p className="text-muted-foreground text-xs">{abandoned} abandoned, not counted.</p>}
    </div>
  );
}
