import { ArrowRight, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { HUE_SOFT, type Hue } from "@/lib/hues";
import { cn } from "@/lib/utils";

/** One Home section: hue icon tile, title, an optional link to the page that has the detail. */
export function Panel(props: {
  title: string;
  icon: LucideIcon;
  hue: Hue;
  className?: string;
  more?: { label: string; onClick: () => void };
  children: ReactNode;
}) {
  const Icon = props.icon;
  return (
    <section
      aria-label={props.title}
      className={cn(
        "bg-card flex flex-col gap-4 rounded-lg p-4 shadow-xs",
        props.className,
      )}
    >
      <header className="flex items-center gap-2.5">
        <span className={cn("grid size-7 place-items-center rounded-md", HUE_SOFT[props.hue])}>
          <Icon aria-hidden className="size-4" />
        </span>
        <h2 className="text-sm font-semibold">{props.title}</h2>
        {props.more && (
          <Button variant="ghost" size="sm" className="ml-auto" onClick={props.more.onClick}>
            {props.more.label}
            <ArrowRight aria-hidden />
          </Button>
        )}
      </header>
      {props.children}
    </section>
  );
}

/** What a panel shows while its data loads or after it failed. */
export function PanelState({ pending, error }: { pending: boolean; error: Error | null }) {
  if (pending) return <Skeleton className="h-20 w-full" />;
  return <p className="text-tone-danger-fg text-sm">{error?.message ?? "Could not load."}</p>;
}
