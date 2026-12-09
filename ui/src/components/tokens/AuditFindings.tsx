import type { CacheRefresh, TokenAudit, WasteItem } from "@/api/types";
import { formatTokensShort } from "@/lib/format";

const CAUSE: Record<CacheRefresh["cause"], string> = {
  session_start: "New session",
  expired: "Cache expired",
  prefix_changed: "Prompt start changed",
};

const WASTE: Record<WasteItem["kind"], string> = {
  repeat_read: "Read again",
  large_result: "Big result kept",
  cut_output: "Output cut",
  failed_call: "Failed tool calls",
  new_session: "Prompt re-sent per session",
  hidden_fixed: "Unexplained fixed part",
  failed_run: "Failed run",
};

type Item = { key: string; chip: string; tokens: number; who: string; what: string; detail: string };

function Section(props: { title: string; empty: string; items: Item[] }) {
  return (
    <section className="bg-card flex flex-col gap-2 rounded-lg p-4 shadow-xs">
      <h2 className="text-sm font-semibold">{props.title}</h2>
      {props.items.length === 0 && <p className="text-muted-foreground text-sm">{props.empty}</p>}
      <ul className="flex flex-col divide-y divide-border">
        {props.items.map((i) => (
          <li key={i.key} className="flex flex-col gap-0.5 py-2 text-sm">
            <span className="flex flex-wrap items-center gap-2">
              <span className="bg-tone-warning-bg text-tone-warning-fg rounded-md px-1.5 text-xs font-medium">
                {i.chip}
              </span>
              <span className="font-mono tabular-nums">≈{formatTokensShort(i.tokens)}</span>
              <span className="text-muted-foreground text-xs">{i.who}</span>
              <span className="max-w-md truncate font-mono text-xs" title={i.what}>
                {i.what}
              </span>
            </span>
            <span className="text-muted-foreground text-xs">{i.detail}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Turns that wrote the cache again beyond normal session starts, with their cause. */
export function CacheRefreshes({ audit }: { audit: TokenAudit }) {
  const starts = audit.refreshes.filter((r) => r.cause === "session_start").length;
  const items = audit.refreshes
    .filter((r) => r.cause !== "session_start")
    .map((r) => ({
      key: `${r.run_id}-${r.session}-${r.turn}`,
      chip: CAUSE[r.cause],
      tokens: r.tokens,
      who: `${r.agent} · session ${r.session} turn ${r.turn}`,
      what: "",
      detail: r.detail,
    }));
  return (
    <Section
      title="Cache refreshes"
      empty={`None beyond the ${starts} normal session starts.`}
      items={items}
    />
  );
}

/** What the rules think may have been sent for nothing, largest first. */
export function Waste({ audit }: { audit: TokenAudit }) {
  const items = audit.waste.map((w, n) => ({
    key: `${n}-${w.kind}-${w.run_id}`,
    chip: WASTE[w.kind],
    tokens: w.tokens,
    who: w.agent,
    what: w.target,
    detail: w.detail,
  }));
  return <Section title="Possibly sent for nothing" empty="Nothing found by the rules." items={items} />;
}
