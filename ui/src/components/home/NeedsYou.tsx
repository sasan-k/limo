import { PartyPopper } from "lucide-react";

import type { InboxItem } from "@/api/types";
import { StatusBadge } from "@/components/StatusBadge";
import { formatShortTime } from "@/lib/format";

const SHOWN = 4;

/** What waits for a human in this project, newest first (at most four; the Inbox has the rest). */
export function NeedsYou({ items }: { items: InboxItem[] }) {
  if (items.length === 0)
    return (
      <p className="text-muted-foreground flex items-center gap-2 text-sm">
        <PartyPopper aria-hidden className="text-tone-success-fg size-4" />
        Nothing waiting for you.
      </p>
    );
  const newest = [...items].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, SHOWN);
  return (
    <ul className="flex flex-col gap-3">
      {newest.map((item) => (
        <li key={item.id} data-testid={`needs-${item.id}`} className="flex flex-col gap-1 text-sm">
          <div className="flex items-center gap-2">
            <StatusBadge kind="inbox" status={item.kind} />
            <span className="font-mono text-xs">
              {item.ticket ?? item.requirement ?? (item.repo ? `${item.subject} · ${item.repo}` : "")}
            </span>
            <span className="text-muted-foreground ml-auto font-mono text-xs">
              {formatShortTime(item.created_at)}
            </span>
          </div>
          <p className="line-clamp-2">{item.question ?? item.reason}</p>
        </li>
      ))}
    </ul>
  );
}
