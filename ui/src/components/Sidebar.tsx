import { useQuery } from "@tanstack/react-query";
import { Factory, RotateCw, type LucideIcon } from "lucide-react";

import { getJson } from "@/api/client";
import type { CostOverall, EngineVersion, InboxItem } from "@/api/types";
import { formatUsd } from "@/lib/format";
import { HUE_TEXT, PAGE_HUE } from "@/lib/hues";
import { cn } from "@/lib/utils";

function useInboxCount(): number {
  const items = useQuery({ queryKey: ["inbox"], queryFn: () => getJson<InboxItem[]>("/api/inbox") });
  return Array.isArray(items.data) ? items.data.length : 0;
}

/** What every agent run has cost since the 1st of this month, all projects; live via `cost.updated`. Always
 * at the bottom, as one big number (smaller when the sidebar is icons only). The total is on the Cost page. */
function MonthCost() {
  const total = useQuery({
    queryKey: ["costs-total"],
    queryFn: () => getJson<CostOverall>("/api/costs/total"),
  });
  const month = total.data?.month;
  const value = typeof month === "string" ? formatUsd(month) : "—";
  return (
    <div
      role="status"
      aria-label={`cost this month ${value}`}
      className="mt-auto px-1 pb-1 text-center lg:px-1.5 lg:text-left"
    >
      <span className="text-muted-foreground hidden text-xs lg:block">This month</span>
      <span
        data-field="month-cost"
        className="text-foreground text-xs font-light tracking-tight tabular-nums lg:text-3xl"
      >
        {value}
      </span>
    </div>
  );
}

const short = (commit: string | null | undefined) => (commit ? commit.slice(0, 7) : "unknown");

/** The commit the engine runs, so a pull is seen to have reached it; a warning when the checkout moved on
 * since the engine started (pull without restart). Checked again every minute. */
function EngineVersionLine() {
  const version = useQuery({
    queryKey: ["engine-version"],
    queryFn: () => getJson<EngineVersion>("/api/version"),
    refetchInterval: 60_000,
  });
  const v = version.data;
  if (!v) return null;
  const started = `started ${new Date(v.started_at).toLocaleString()}`;
  if (v.stale) {
    return (
      <p
        role="status"
        title={`engine runs ${short(v.commit)}; the checkout is at ${short(v.checkout)}. Restart mise run up.`}
        className="bg-tone-danger-bg text-tone-danger-fg flex items-center gap-1.5 rounded-full px-2 py-1 text-xs font-medium"
      >
        <RotateCw aria-hidden className="size-3.5 shrink-0" />
        <span className="sr-only lg:not-sr-only">Restart engine · runs {short(v.commit)}</span>
      </p>
    );
  }
  return (
    <p role="status" title={started} className="text-muted-foreground px-1 text-[11px] lg:px-1.5">
      <span className="sr-only lg:not-sr-only">engine </span>
      <span className="font-mono">{short(v.commit)}</span>
    </p>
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

/** Left navigation: logo, one item per page (Inbox shows how many things wait for a human), this month's cost and the engine's commit at the bottom. */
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
      <MonthCost />
      <EngineVersionLine />
    </aside>
  );
}
