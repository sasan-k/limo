import type { ReactNode } from "react";

import { Card } from "@/components/ui/card";

/** One block of the Settings page: section title + one-line description, then its controls on a card. */
export function SettingsSection(props: {
  title: string;
  description: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-label={props.title} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <h2 className="text-sm font-semibold">{props.title}</h2>
          <p className="text-muted-foreground text-xs">{props.description}</p>
        </div>
        {props.actions}
      </div>
      <Card className="gap-4 p-4">{props.children}</Card>
    </section>
  );
}

/** A labelled form control, label above. */
export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex min-w-0 flex-col gap-1.5 text-sm font-medium">
      {label}
      {children}
    </label>
  );
}

/** One read-only fact: label left, value (mono) right. */
export function Fact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex min-w-0 items-baseline justify-between gap-4 border-b border-border py-1.5 text-sm last:border-b-0">
      <dt className="text-muted-foreground shrink-0">{label}</dt>
      <dd className="min-w-0 truncate text-right font-mono text-xs">{value}</dd>
    </div>
  );
}
