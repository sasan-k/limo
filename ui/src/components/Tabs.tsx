import { useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";

import { cn } from "@/lib/utils";

export type Tab = {
  /** The panel's region name (also its id). */
  label: string;
  title: string;
  /** A short hint beside the title, e.g. the scenario ids. */
  note?: string;
  /** Rendered only while the tab is open, so what it loads is fetched on demand. */
  render: () => ReactNode;
};

/** A row of tabs over one panel: plain text, the open one underlined. ←/→ move between tabs. */
export function Tabs(props: { label: string; tabs: Tab[]; initial?: string }) {
  const { tabs } = props;
  const [open, setOpen] = useState(props.initial ?? tabs[0]?.label);
  const current = tabs.find((t) => t.label === open) ?? tabs[0];
  if (!current) return null;
  const onKey = (e: KeyboardEvent) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const i = (tabs.indexOf(current) + step + tabs.length) % tabs.length;
    setOpen(tabs[i].label);
    document.getElementById(tabId(tabs[i].label))?.focus();
  };
  return (
    <div className="flex flex-col gap-3">
      <div
        role="tablist"
        aria-label={props.label}
        onKeyDown={onKey}
        className="flex flex-wrap gap-x-4 border-b"
      >
        {tabs.map((t) => (
          <TabButton key={t.label} tab={t} selected={t === current} onSelect={() => setOpen(t.label)} />
        ))}
      </div>
      <div role="tabpanel" id={panelId(current.label)} aria-labelledby={tabId(current.label)}>
        <section aria-label={current.label} className="flex flex-col gap-2">
          {current.render()}
        </section>
      </div>
    </div>
  );
}

function TabButton(props: { tab: Tab; selected: boolean; onSelect: () => void }) {
  const { tab: t, selected } = props;
  return (
    <button
      type="button"
      role="tab"
      id={tabId(t.label)}
      aria-selected={selected}
      aria-controls={panelId(t.label)}
      tabIndex={selected ? 0 : -1}
      onClick={props.onSelect}
      className={cn(
        "-mb-px border-b-2 py-1.5 text-sm font-medium whitespace-nowrap",
        selected
          ? "border-foreground text-foreground"
          : "text-muted-foreground hover:text-foreground border-transparent",
      )}
    >
      {t.title}
      {t.note && <span className="text-muted-foreground ml-1.5 text-xs font-normal">{t.note}</span>}
    </button>
  );
}

const tabId = (label: string) => `tab-${label.replace(/ /g, "-")}`;
const panelId = (label: string) => `panel-${label.replace(/ /g, "-")}`;
