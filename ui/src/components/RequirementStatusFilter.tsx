import { useEffect, useState } from "react";

import type { Requirement } from "@/api/types";
import { StatusBadge } from "@/components/StatusBadge";
import { cn } from "@/lib/utils";

type Status = Requirement["status"];

const ORDER: Status[] = ["new", "specifying", "questions", "ticketed", "failed", "done"];
const KEY = "limo-plan-hidden-statuses";
const DEFAULT_HIDDEN: Status[] = ["done"];

function readHidden(): Status[] {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(KEY) ?? "null");
    return Array.isArray(raw) ? raw.filter((s): s is Status => ORDER.includes(s as Status)) : DEFAULT_HIDDEN;
  } catch {
    return DEFAULT_HIDDEN;
  }
}

/** Statuses hidden from the requirement list, remembered across reloads; done is hidden by default. */
export function useHiddenStatuses() {
  const [hidden, setHidden] = useState<Status[]>(readHidden);
  useEffect(() => {
    localStorage.setItem(KEY, JSON.stringify(hidden));
  }, [hidden]);
  const toggle = (s: Status) => setHidden((h) => (h.includes(s) ? h.filter((x) => x !== s) : [...h, s]));
  return { hidden, toggle };
}

/** One toggle chip per status present in the list, with its count; a pressed chip is shown. */
export function RequirementStatusFilter(props: {
  items: Requirement[];
  hidden: Status[];
  onToggle: (s: Status) => void;
}) {
  const present = ORDER.filter((s) => props.items.some((r) => r.status === s));
  if (present.length < 2 && !present.some((s) => props.hidden.includes(s))) return null;
  return (
    <div
      role="group"
      aria-label="Status filter"
      className="flex flex-wrap gap-1.5 border-b border-border px-3 py-2"
    >
      {present.map((s) => {
        const shown = !props.hidden.includes(s);
        const count = props.items.filter((r) => r.status === s).length;
        return (
          <button
            key={s}
            type="button"
            aria-pressed={shown}
            aria-label={`${s} (${count})`}
            className={cn(
              "focus-visible:ring-ring flex items-center gap-1 rounded-md outline-none focus-visible:ring-2",
              !shown && "opacity-40 grayscale",
            )}
            onClick={() => props.onToggle(s)}
          >
            <StatusBadge kind="requirement" status={s} label={`${s.replace("_", " ")} ${count}`} />
          </button>
        );
      })}
    </div>
  );
}
