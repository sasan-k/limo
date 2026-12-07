import {
  AlertTriangle,
  CheckCheck,
  CheckCircle2,
  Circle,
  CornerUpRight,
  Loader2,
  MessageSquare,
  OctagonX,
  PlayCircle,
  XCircle,
  type LucideIcon,
} from "lucide-react";

import type { RunActivityView } from "@/api/types";
import { formatShortTime } from "@/lib/format";
import { cn } from "@/lib/utils";

type Step = RunActivityView["steps"][number];
type Item = RunActivityView["story"][number];

const STEP_LOOK: Record<Step["state"], { icon: LucideIcon; tone: string; label: string }> = {
  pending: { icon: Circle, tone: "text-muted-foreground", label: "not started" },
  running: { icon: Loader2, tone: "text-tone-progress-fg", label: "working on it" },
  passed: { icon: CheckCircle2, tone: "text-tone-success-fg", label: "passed" },
  problem: { icon: AlertTriangle, tone: "text-tone-warning-fg", label: "hit a problem, trying a fix" },
  stopped: { icon: OctagonX, tone: "text-tone-danger-fg", label: "stopped" },
  earlier: { icon: CheckCheck, tone: "text-tone-success-fg", label: "passed in an earlier build" },
};

const ITEM_LOOK: Record<Item["kind"], { icon: LucideIcon; tone: string; label: string }> = {
  step: { icon: PlayCircle, tone: "text-tone-progress-fg", label: "Starts" },
  passed: { icon: CheckCircle2, tone: "text-tone-success-fg", label: "Passed" },
  problem: { icon: AlertTriangle, tone: "text-tone-warning-fg", label: "Problem" },
  deviation: { icon: CornerUpRight, tone: "text-tone-info-fg", label: "Outside the plan" },
  stopped: { icon: OctagonX, tone: "text-tone-danger-fg", label: "Stopped" },
  failed: { icon: XCircle, tone: "text-tone-danger-fg", label: "Failed" },
  says: { icon: MessageSquare, tone: "text-muted-foreground", label: "Says" },
};

/** The build's plan steps as a checklist: which passed, which it is on, where it hit a problem. */
export function StepList({ steps }: { steps: Step[] }) {
  if (steps.length === 0) return null;
  const done = steps.filter((s) => s.state === "passed" || s.state === "earlier").length;
  return (
    <section aria-label="steps" className="flex flex-col gap-1.5">
      <h4 className="text-xs font-semibold">
        Steps · {done} of {steps.length} passed
      </h4>
      <ol className="flex flex-col gap-1 text-sm">
        {steps.map((s) => {
          const look = STEP_LOOK[s.state];
          const Icon = look.icon;
          return (
            <li key={s.id} className="flex items-start gap-2" data-state={s.state}>
              <Icon
                aria-label={look.label}
                className={cn(
                  "mt-0.5 size-4 shrink-0",
                  look.tone,
                  s.state === "running" && "motion-safe:animate-spin",
                )}
              />
              <span className={cn(s.state === "pending" && "text-muted-foreground")}>
                <span className="font-mono text-xs">{s.id}</span> {s.title}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

/** What happened, newest first, in plain words: the agent's narration, its messages and failed commands. */
export function StoryList({ items }: { items: Item[] }) {
  if (items.length === 0)
    return (
      <p className="text-muted-foreground text-xs">
        Nothing told yet: the agent is reading the plan and its files.
      </p>
    );
  return (
    <section aria-label="story" className="flex flex-col gap-1.5">
      <h4 className="text-xs font-semibold">What happened, newest first</h4>
      <ol className="flex max-h-96 flex-col gap-2 overflow-y-auto text-sm">
        {[...items].reverse().map((item, i) => {
          const look = ITEM_LOOK[item.kind];
          const Icon = look.icon;
          return (
            <li key={`${item.at}-${i}`} className="flex items-start gap-2">
              <Icon aria-hidden className={cn("mt-0.5 size-4 shrink-0", look.tone)} />
              <div className="flex min-w-0 flex-col gap-0.5">
                <span>
                  <span className={cn("font-medium", look.tone)}>{look.label}</span>
                  {item.step && <span className="font-mono text-xs"> {item.step}</span>}
                  <span className="text-muted-foreground font-mono text-xs">
                    {" "}
                    {formatShortTime(item.at).slice(6)}
                  </span>
                </span>
                <span className="break-words whitespace-pre-line">{item.text}</span>
                {item.detail && (
                  <code className="bg-muted text-muted-foreground rounded-md p-2 font-mono text-xs break-all whitespace-pre-wrap">
                    {item.detail}
                  </code>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
