import { Coins, Cpu, Wrench } from "lucide-react";

import type { Run } from "@/api/types";
import { formatTokens, formatTokensShort, formatUsd, totalTokens } from "@/lib/format";
import { agentHue, HUE_SOFT, HUE_SOLID, PAGE_HUE, type Hue } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";

type AgentSpend = { agent: string; runs: number; micros: number; tokens: number; tools: number };

/** Spend per agent on this ticket, from its runs, in the order each agent first ran. */
export function agentSpend(runs: Run[]): AgentSpend[] {
  const byAgent = new Map<string, AgentSpend>();
  for (const run of [...runs].reverse()) {
    const row = byAgent.get(run.agent) ?? { agent: run.agent, runs: 0, micros: 0, tokens: 0, tools: 0 };
    row.runs += 1;
    row.micros += Math.round(Number(run.cost ?? 0) * 1e6);
    row.tokens += totalTokens(run);
    row.tools += run.tool_calls ?? 0;
    byAgent.set(run.agent, row);
  }
  return [...byAgent.values()];
}

const usd = (micros: number) => formatUsd(String(micros / 1e6));

/** Token kinds, each in its own hue, for the stacked bar and its legend. */
const KINDS: Array<{ key: "input" | "output" | "cache_read" | "cache_write"; label: string; hue: Hue }> = [
  { key: "input", label: "input", hue: 4 },
  { key: "output", label: "output", hue: 2 },
  { key: "cache_read", label: "cache read", hue: 8 },
  { key: "cache_write", label: "cache write", hue: 6 },
];

function tokenKinds(runs: Run[]): Record<(typeof KINDS)[number]["key"], number> {
  const sum = { input: 0, output: 0, cache_read: 0, cache_write: 0 };
  for (const run of runs) for (const k of KINDS) sum[k.key] += run.tokens?.[k.key] ?? 0;
  return sum;
}

function Tile(props: {
  label: string;
  value: string;
  note: string;
  hue: Hue;
  icon: typeof Coins;
  testId: string;
}) {
  const Icon = props.icon;
  return (
    <div
      data-testid={props.testId}
      className={cn("flex flex-col gap-0.5 rounded-md p-3", HUE_SOFT[props.hue])}
    >
      <span className="flex items-center gap-1.5 text-xs font-medium">
        <Icon aria-hidden className="size-3.5" />
        {props.label}
      </span>
      <span className="font-mono text-xl font-semibold tabular-nums">{props.value}</span>
      <span className="text-xs opacity-80">{props.note}</span>
    </div>
  );
}

function TokenBar({ runs, total }: { runs: Run[]; total: number }) {
  const kinds = tokenKinds(runs);
  return (
    <div className="flex flex-col gap-1.5">
      <div aria-hidden className="bg-muted flex h-2 overflow-hidden rounded-full">
        {KINDS.map((k) => (
          <span
            key={k.key}
            className={HUE_SOLID[k.hue]}
            style={{ width: `${(kinds[k.key] / total) * 100}%` }}
          />
        ))}
      </div>
      <ul aria-label="tokens by kind" className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
        {KINDS.map((k) => (
          <li key={k.key} className="flex items-center gap-1.5">
            <span aria-hidden className={cn("size-2 rounded-full", HUE_SOLID[k.hue])} />
            <span className="text-muted-foreground">{k.label}</span>
            <span className="font-mono tabular-nums">{formatTokensShort(kinds[k.key])}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function AgentRow({ row, maxMicros }: { row: AgentSpend; maxMicros: number }) {
  const hue = agentHue(row.agent);
  return (
    <li data-testid={`cost-${row.agent}`} className="flex flex-col gap-1">
      <span className="flex items-center gap-2 text-sm">
        <span
          className={cn("flex items-center gap-1.5 rounded-md px-1.5 leading-6 capitalize", HUE_SOFT[hue])}
        >
          <AgentIcon agent={row.agent} className="size-3.5" />
          {row.agent}
        </span>
        <span className="text-muted-foreground text-xs">{row.runs === 1 ? "1 run" : `${row.runs} runs`}</span>
        <span
          title={formatTokens(row.tokens)}
          className="text-muted-foreground ml-auto font-mono text-xs tabular-nums"
        >
          {formatTokensShort(row.tokens)} tok
        </span>
        <span className="text-muted-foreground w-16 text-right font-mono text-xs tabular-nums">
          {row.tools} calls
        </span>
        <span className="w-14 text-right font-mono text-xs font-semibold tabular-nums">
          {usd(row.micros)}
        </span>
      </span>
      <span aria-hidden className="bg-muted h-1.5 overflow-hidden rounded-full">
        <span
          className={cn("block h-full rounded-full", HUE_SOLID[hue])}
          style={{ width: `${maxMicros ? (row.micros / maxMicros) * 100 : 0}%` }}
        />
      </span>
    </li>
  );
}

const sum = (rows: AgentSpend[], key: "micros" | "tokens" | "tools") => rows.reduce((t, r) => t + r[key], 0);

function Totals({ rows, runs }: { rows: AgentSpend[]; runs: number }) {
  const tools = sum(rows, "tools");
  const tokens = sum(rows, "tokens");
  return (
    <div className="grid grid-cols-3 gap-2">
      <Tile
        testId="cost-total"
        label="Cost"
        value={usd(sum(rows, "micros"))}
        note={`${runs} ${runs === 1 ? "run" : "runs"}`}
        hue={PAGE_HUE.Cost!}
        icon={Coins}
      />
      <Tile
        testId="tokens-total"
        label="Tokens"
        value={formatTokensShort(tokens)}
        note={formatTokens(tokens)}
        hue={PAGE_HUE.Board!}
        icon={Cpu}
      />
      <Tile
        testId="tools-total"
        label="Tool calls"
        value={String(tools)}
        note={`${Math.round(tools / Math.max(runs, 1))} per run`}
        hue={PAGE_HUE.Architecture!}
        icon={Wrench}
      />
    </div>
  );
}

/** What the ticket has cost so far: total dollars, tokens and tool calls, tokens by kind, and per agent
 * (runs, tokens, tool calls, $). */
export function TicketSpend({ runs }: { runs: Run[] }) {
  const rows = agentSpend(runs);
  if (rows.length === 0) return null;
  const tokens = sum(rows, "tokens");
  const maxMicros = Math.max(...rows.map((r) => r.micros));
  return (
    <section aria-label="cost by agent" className="flex flex-col gap-3">
      <h3 className="text-hue-4-fg text-sm font-semibold">Cost, tokens and tool calls</h3>
      <Totals rows={rows} runs={runs.length} />
      {tokens > 0 && <TokenBar runs={runs} total={tokens} />}
      <ul className="flex flex-col gap-2.5">
        {rows.map((r) => (
          <AgentRow key={r.agent} row={r} maxMicros={maxMicros} />
        ))}
      </ul>
    </section>
  );
}
