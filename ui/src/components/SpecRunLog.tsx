import type { SpecRun, ToolCall } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { formatTime, formatTokens, formatUsd } from "@/lib/format";

function totalTokens(run: SpecRun["run"]): number {
  const t = run.tokens;
  return t ? t.input + t.output + t.cache_read + t.cache_write : 0;
}

function CallRows({ calls }: { calls: ToolCall[] }) {
  return (
    <table className="w-full text-left text-sm">
      <thead className="text-muted-foreground text-xs">
        <tr>
          <th className="py-1 pr-3 font-medium">tool</th>
          <th className="py-1 pr-3 font-medium">target</th>
          <th className="py-1 pr-3 font-medium">status</th>
          <th className="py-1 font-medium">result</th>
        </tr>
      </thead>
      <tbody>
        {calls.map((call, i) => (
          <tr key={`${call.seq}-${i}`} className="border-t border-border align-top">
            <td className="py-1 pr-3">{call.name}</td>
            <td className="py-1 pr-3 font-mono text-xs break-all">{call.target}</td>
            <td className="py-1 pr-3">{call.status}</td>
            <td className="text-muted-foreground py-1 text-xs break-all">{call.summary}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** One spec run: what was put into its prompt, what it read or ran on demand, and its tokens and cost. */
export function SpecRunLog({ spec }: { spec: SpecRun }) {
  const preloads = spec.calls.filter((c) => c.name === "preload");
  const calls = spec.calls.filter((c) => c.name !== "preload");
  const { run } = spec;
  return (
    <section
      aria-label={`spec run ${run.id}`}
      className="flex flex-col gap-3 rounded-lg border border-border p-3"
    >
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Badge variant={run.status === "failed" ? "destructive" : "secondary"}>{run.status}</Badge>
        <span>{formatTime(run.created_at)}</span>
        <span data-field="tokens">{formatTokens(totalTokens(run))}</span>
        <span data-field="cost">{formatUsd(run.cost ?? "0")}</span>
        <span className="text-muted-foreground">{run.model}</span>
      </div>
      {run.error && <p className="text-destructive text-sm">{run.error}</p>}
      <div className="flex flex-col gap-1">
        <h4 className="text-sm font-medium">Loaded into the prompt</h4>
        <ul aria-label="preloaded files" className="text-sm">
          {preloads.map((p) => (
            <li key={p.target}>
              <span className="font-mono text-xs">{p.target}</span>{" "}
              <span className="text-muted-foreground">({p.summary})</span>
            </li>
          ))}
        </ul>
      </div>
      <div className="flex flex-col gap-1">
        <h4 className="text-sm font-medium">Read and run on demand</h4>
        {calls.length === 0 ? (
          <p className="text-muted-foreground text-sm">Nothing yet.</p>
        ) : (
          <CallRows calls={calls} />
        )}
      </div>
    </section>
  );
}
