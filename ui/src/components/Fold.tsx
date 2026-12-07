import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

/** A section of the ticket details that folds: its heading (with a chevron) opens and closes it. `open`: how
 * it starts. The content stays in the page while folded. */
export function Fold(props: { label: string; title: string; open?: boolean; children: ReactNode }) {
  return (
    <section aria-label={props.label}>
      <details open={props.open ?? false} className="group">
        <summary className="flex cursor-pointer list-none items-center gap-1.5 select-none [&::-webkit-details-marker]:hidden">
          <ChevronRight
            aria-hidden
            className="text-muted-foreground size-4 transition-transform group-open:rotate-90"
          />
          <h3 className="text-hue-4-fg text-sm font-semibold">{props.title}</h3>
        </summary>
        <div className="mt-2 flex flex-col gap-2">{props.children}</div>
      </details>
    </section>
  );
}
