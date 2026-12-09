import type { TokenAudit } from "@/api/types";
import { total } from "@/components/tokens/shared";
import { formatTokensShort, formatUsd } from "@/lib/format";

function Tile(props: { label: string; value: string; hint: string }) {
  return (
    <div className="bg-card flex min-w-40 flex-1 flex-col gap-1 rounded-lg p-4 shadow-xs">
      <span className="text-muted-foreground text-xs">{props.label}</span>
      <span className="font-mono text-2xl font-light tabular-nums">{props.value}</span>
      <span className="text-muted-foreground text-xs">{props.hint}</span>
    </div>
  );
}

/** The scope's headline numbers. */
export function AuditTiles({ audit }: { audit: TokenAudit }) {
  const t = audit.totals;
  const prompt = t.input + t.cache_read + t.cache_write;
  const hit = prompt ? Math.round((t.cache_read / prompt) * 100) : 0;
  const rewritten = audit.refreshes
    .filter((r) => r.cause !== "session_start")
    .reduce((n, r) => n + r.tokens, 0);
  const waste = audit.waste.filter((w) => w.kind !== "failed_run").reduce((n, w) => n + w.tokens, 0);
  return (
    <div className="flex flex-wrap gap-4">
      <Tile
        label="Tokens"
        value={formatTokensShort(total(t))}
        hint={`${formatUsd(audit.cost)} over ${audit.runs.length} runs`}
      />
      <Tile label="Read from cache" value={`${hit}%`} hint="of everything sent as prompt" />
      <Tile
        label="Cache rewritten"
        value={formatTokensShort(rewritten)}
        hint="beyond normal session starts"
      />
      <Tile label="Possibly avoidable" value={`≈${formatTokensShort(waste)}`} hint="estimated, see below" />
    </div>
  );
}
