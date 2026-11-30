import { CircleX, RotateCcw, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { TONE_BADGE, type Tone } from "@/lib/status";

/** A tinted callout with an icon: questions waiting, errors, hints. */
export function Notice(props: { tone: Tone; icon: LucideIcon; children: ReactNode; action?: ReactNode }) {
  const Icon = props.icon;
  return (
    <div
      role="note"
      className={cn("flex items-start gap-3 rounded-md border px-3 py-2.5 text-sm", TONE_BADGE[props.tone])}
    >
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <div className="flex min-w-0 flex-1 flex-col gap-1 break-words">{props.children}</div>
      {props.action}
    </div>
  );
}

/** Load or save error, with Retry when the caller can refetch. */
export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const retry = onRetry && (
    <Button size="sm" variant="outline" onClick={onRetry}>
      <RotateCcw aria-hidden />
      Retry
    </Button>
  );
  return (
    <Notice tone="danger" icon={CircleX} action={retry}>
      <p>{message}</p>
    </Notice>
  );
}

/** Nothing to show yet: icon, one sentence and, when there is one, the action that fills it. */
export function EmptyState(props: { icon: LucideIcon; children: ReactNode; action?: ReactNode }) {
  const Icon = props.icon;
  return (
    <div className="text-muted-foreground flex flex-col items-center gap-3 rounded-lg border border-dashed border-border px-6 py-12 text-center text-sm">
      <Icon aria-hidden className="size-8" />
      <p>{props.children}</p>
      {props.action}
    </div>
  );
}

/** Placeholder while a page's data loads. */
export function Loading({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="flex flex-col gap-3">
      <span className="sr-only">{label}</span>
      <Skeleton className="h-5 w-48" />
      <Skeleton className="h-24 w-full" />
      <Skeleton className="h-24 w-full" />
    </div>
  );
}
