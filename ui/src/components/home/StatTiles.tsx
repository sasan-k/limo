import type { LucideIcon } from "lucide-react";

import { HUE_SOFT, type Hue } from "@/lib/hues";
import { TONE_SURFACE, type Tone } from "@/lib/status";
import { cn } from "@/lib/utils";

export type Stat = { label: string; value: string; note: string; icon: LucideIcon; hue: Hue; tone?: Tone };

function StatTile({ stat }: { stat: Stat }) {
  const Icon = stat.icon;
  return (
    <div
      data-testid={`stat-${stat.label}`}
      data-tone={stat.tone ?? "neutral"}
      className={cn("flex flex-col gap-2 rounded-lg p-5 shadow-xs", TONE_SURFACE[stat.tone ?? "neutral"])}
    >
      <div className="text-muted-foreground flex items-center gap-2 text-sm">
        <span className={cn("grid size-6 place-items-center rounded-full", HUE_SOFT[stat.hue])}>
          <Icon aria-hidden className="size-3.5" />
        </span>
        {stat.label}
      </div>
      <span data-field="value" className="text-4xl font-light tracking-tight tabular-nums">
        {stat.value}
      </span>
      <span className="text-muted-foreground text-xs">{stat.note}</span>
    </div>
  );
}

/** The headline numbers, one tile each: label, big value, one line of context. */
export function StatTiles({ stats }: { stats: Stat[] }) {
  return (
    <div role="group" aria-label="headline" className="grid grid-cols-2 gap-4 md:grid-cols-3">
      {stats.map((stat) => (
        <StatTile key={stat.label} stat={stat} />
      ))}
    </div>
  );
}
