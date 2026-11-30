import type { LucideIcon } from "lucide-react";

import { cn } from "@/lib/utils";

/** Labelled native select styled with theme tokens; `hideLabel` keeps the label for screen readers only. */
export function Select(props: {
  label: string;
  value: string;
  options: string[];
  /** Shown text per option value; the value itself when missing. */
  labels?: Record<string, string>;
  onChange: (value: string) => void;
  icon?: LucideIcon;
  hideLabel?: boolean;
}) {
  const Icon = props.icon;
  return (
    <label className="flex items-center gap-2 text-sm">
      {Icon && <Icon aria-hidden className="text-muted-foreground size-4" />}
      <span className={cn("text-muted-foreground", props.hideLabel && "sr-only")}>{props.label}</span>
      <select
        className="focus-visible:ring-ring h-8 rounded-md border border-border bg-card px-2 text-sm font-medium outline-none focus-visible:ring-2"
        value={props.value}
        onChange={(e) => props.onChange(e.target.value)}
      >
        {props.options.map((o) => (
          <option key={o} value={o}>
            {props.labels?.[o] ?? o}
          </option>
        ))}
      </select>
    </label>
  );
}
