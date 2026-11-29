import { cn } from "@/lib/utils";
import { statusLook, TONE_BADGE, type StatusKind } from "@/lib/status";

/** Any status as a soft pill: tone color, icon and label (ui.md › Status badges). */
export function StatusBadge(props: { kind: StatusKind; status: string; label?: string; field?: string }) {
  const { tone, icon: Icon, spin } = statusLook(props.kind, props.status);
  return (
    <span
      data-field={props.field}
      data-tone={tone}
      className={cn(
        "inline-flex h-[22px] items-center gap-1 rounded-md border px-2 text-xs font-medium whitespace-nowrap",
        TONE_BADGE[tone],
      )}
    >
      <Icon aria-hidden className={cn("size-3.5 shrink-0", spin && "motion-safe:animate-spin")} />
      {props.label ?? props.status.replace("_", " ")}
    </span>
  );
}
