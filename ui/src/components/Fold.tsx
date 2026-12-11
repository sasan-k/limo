import { ChevronRight } from "lucide-react";
import { useState } from "react";
import type { ReactNode } from "react";

/** A section of the ticket details that folds: its heading (with a chevron) opens and closes it. `open`: how
 * it starts. The content stays in the page while folded, unless `lazy`: then it mounts on first open (so what
 * it loads is fetched only on demand) and stays mounted after. `note`: a short hint beside the title. */
export function Fold(props: {
  label: string;
  title: string;
  open?: boolean;
  lazy?: boolean;
  note?: string;
  children: ReactNode;
}) {
  const [opened, setOpened] = useState(props.open ?? false);
  return (
    <section aria-label={props.label}>
      <details
        open={props.open ?? false}
        className="group"
        onToggle={(e) => {
          if ((e.currentTarget as HTMLDetailsElement).open) setOpened(true);
        }}
      >
        <summary className="flex cursor-pointer list-none items-center gap-1.5 select-none [&::-webkit-details-marker]:hidden">
          <ChevronRight
            aria-hidden
            className="text-muted-foreground size-4 transition-transform group-open:rotate-90"
          />
          <h3 className="text-hue-4-fg text-sm font-semibold">{props.title}</h3>
          {props.note && <span className="text-muted-foreground text-xs">{props.note}</span>}
        </summary>
        <div className="mt-2 flex flex-col gap-2">{!props.lazy || opened ? props.children : null}</div>
      </details>
    </section>
  );
}
