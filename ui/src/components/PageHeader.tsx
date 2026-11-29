import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

/** Top of every page: icon, title, one-line description, and the page's actions on the right. */
export function PageHeader(props: {
  icon: LucideIcon;
  title: string;
  description: string;
  actions?: ReactNode;
}) {
  const Icon = props.icon;
  return (
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="flex items-center gap-3 text-3xl font-normal tracking-tight">
          <span className="grid size-10 place-items-center rounded-md border border-border bg-card text-foreground">
            <Icon aria-hidden className="size-5" />
          </span>
          {props.title}
        </h1>
        <p className="text-muted-foreground text-sm">{props.description}</p>
      </div>
      {props.actions && <div className="flex flex-wrap items-center gap-2">{props.actions}</div>}
    </header>
  );
}
