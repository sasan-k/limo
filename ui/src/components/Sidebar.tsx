import { useQuery } from "@tanstack/react-query";
import { Factory, type LucideIcon } from "lucide-react";

import { getJson } from "@/api/client";
import type { CostOverall, InboxItem } from "@/api/types";
import { formatUsd } from "@/lib/format";
import { HUE_TEXT, PAGE_HUE } from "@/lib/hues";
import { cn } from "@/lib/utils";

function useInboxCount(): number {
  const items = useQuery({ queryKey: ["inbox"], queryFn: () => getJson<InboxItem[]>("/api/inbox") });
  return Array.isArray(items.data) ? items.data.length : 0;
}

/** What every agent run has cost so far, all projects; live via `cost.updated`. Always at the bottom,
 * as one big number (smaller when the sidebar is icons only). */
function TotalCost() {
  const total = useQuery({
    queryKey: ["costs-total"],
    queryFn: () => getJson<CostOverall>("/api/costs/total"),
  });
  const overall = total.data?.overall;
  const value = typeof overall === "string" ? formatUsd(overall) : "—";
  return (
    <div
      role="status"
      aria-label={`total cost ${value}`}
      className="mt-auto px-1 pb-1 text-center lg:px-1.5 lg:text-left"
    >
      <span
        data-field="total-cost"
        className="text-foreground text-xs font-light tracking-tight tabular-nums lg:text-3xl"
      >
        {value}
      </span>
    </div>
  );
}

function NavItem(props: {
  name: string;
  icon: LucideIcon;
  active: boolean;
  count: number;
  onClick: () => void;
}) {
  const Icon = props.icon;
  return (
    <button
      type="button"
      title={props.name}
      aria-current={props.active ? "page" : undefined}
      onClick={props.onClick}
      className={cn(
        "text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-ring flex items-center gap-3 rounded-full px-3 py-2 text-sm font-medium outline-none focus-visible:ring-2",
        props.active &&
          "bg-sidebar-accent text-sidebar-accent-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground [&_svg]:text-current",
      )}
    >
      <Icon aria-hidden className={cn("size-4 shrink-0", HUE_TEXT[PAGE_HUE[props.name] ?? 1])} />
      <span className="sr-only lg:not-sr-only">{props.name}</span>
      {props.count > 0 && (
        <span
          aria-hidden
          className="bg-primary text-primary-foreground ml-auto hidden min-w-5 rounded-full px-1.5 text-center text-[11px] leading-[18px] font-semibold tabular-nums lg:inline"
        >
          {props.count}
        </span>
      )}
    </button>
  );
}

/** Left navigation: logo, one item per page (Inbox shows how many things wait for a human), total cost at the bottom. */
export function Sidebar<P extends string>(props: {
  pages: Record<P, LucideIcon>;
  page: P;
  onSelect: (page: P) => void;
}) {
  const inbox = useInboxCount();
  return (
    <aside className="bg-sidebar sticky top-0 flex h-screen w-14 shrink-0 flex-col gap-6 p-2 lg:w-56 lg:p-3">
      <div className="flex items-center gap-2 px-1 pt-1 text-base font-bold lg:px-1.5">
        <span className="grid size-7 place-items-center rounded-full bg-brand-mark text-white">
          <Factory aria-hidden className="size-4" />
        </span>
        <span className="sr-only lg:not-sr-only">Limo</span>
      </div>
      <nav aria-label="pages" className="flex flex-col gap-0.5">
        {(Object.keys(props.pages) as P[]).map((name) => (
          <NavItem
            key={name}
            name={name}
            icon={props.pages[name]}
            active={name === props.page}
            count={name === "Inbox" ? inbox : 0}
            onClick={() => props.onSelect(name)}
          />
        ))}
      </nav>
      <TotalCost />
    </aside>
  );
}
