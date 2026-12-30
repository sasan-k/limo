import type { CostlyRun, TokenAudit } from "@/api/types";
import { agentName } from "@/lib/agentName";
import { formatTokensShort, formatUsd } from "@/lib/format";
import { AgentIcon } from "@/lib/icons";

const PART: Record<CostlyRun["parts"][number]["kind"], string> = {
  output: "Output",
  cache_write: "New prompt content",
  cache_read: "Re-sending the session",
  input: "Uncached input",
};

const REASON: Record<CostlyRun["reasons"][number]["kind"], string> = {
  did_not_finish: "Did not finish",
  repeat_run: "Done again",
  above_usual: "More than usual",
  other_model: "Another model",
  long_prompt: "Very long prompt",
  cache_missed: "Cache missed",
  extra_sessions: "Extra sessions",
  big_results: "Big results kept",
};

function percent(part: string, whole: string): string {
  return `${Math.round((Number(part) / Number(whole)) * 100)}%`;
}

function usual(run: CostlyRun): string {
  if (run.usual_cost == null) return "too few other runs to know its usual cost";
  return `${run.times_usual}× its usual ${formatUsd(run.usual_cost)}`;
}

function Head({ run }: { run: CostlyRun }) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <AgentIcon agent={run.agent} className="size-4" />
      <span className="font-medium">{agentName(run.agent)}</span>
      <span className="text-muted-foreground font-mono text-xs">
        {run.ticket ?? ""} #{run.attempt}
      </span>
      <span className="font-mono tabular-nums">{formatUsd(run.cost)}</span>
      <span className="text-muted-foreground text-xs">
        {`${Math.round(run.share * 100)}% of the total · ${usual(run)} · ${run.model}`}
      </span>
    </div>
  );
}

function Reasons({ run }: { run: CostlyRun }) {
  return (
    <ul className="flex flex-col gap-1 text-xs">
      {run.reasons.map((r) => (
        <li key={`${r.kind}-${r.detail}`} className="flex flex-wrap items-baseline gap-2">
          <span className="bg-tone-warning-bg text-tone-warning-fg rounded-md px-1.5 font-medium">
            {REASON[r.kind]}
          </span>
          {r.cost != null && <span className="font-mono tabular-nums">≈{formatUsd(r.cost)}</span>}
          <span className="text-muted-foreground wrap-anywhere">{r.detail}</span>
        </li>
      ))}
    </ul>
  );
}

function Started({ run }: { run: CostlyRun }) {
  return (
    <>
      {run.started_after && (
        <p className="text-muted-foreground text-xs wrap-anywhere">Started after {run.started_after}</p>
      )}
      {run.note && <p className="text-muted-foreground text-xs wrap-anywhere">Told: {run.note}</p>}
    </>
  );
}

/** The runs that made most of the cost, or cost far more than usual: what each paid for and why. */
export function CostlyRuns({ audit }: { audit: TokenAudit }) {
  return (
    <section aria-label="High cost runs" className="bg-card flex flex-col gap-3 rounded-lg p-4 shadow-xs">
      <h2 className="text-sm font-semibold">High cost runs</h2>
      <p className="text-muted-foreground text-xs">
        {audit.costly.length === 0
          ? "No run has a recorded cost."
          : "Causes overlap, so they do not add up. Analyze finds the root cause behind them."}
      </p>
      <ul className="flex flex-col divide-y divide-border">
        {audit.costly.map((run) => (
          <li key={run.run_id} className="flex flex-col gap-2 py-3">
            <Head run={run} />
            <p className="text-xs">
              {`Paid for: ${run.parts
                .filter((p) => Number(p.cost) >= 0.005)
                .map(
                  (p) =>
                    `${PART[p.kind]} ≈${formatUsd(p.cost)} (${percent(p.cost, run.cost)}), ${formatTokensShort(p.tokens)} tokens`,
                )
                .join(" · ")}`}
            </p>
            <Reasons run={run} />
            <Started run={run} />
          </li>
        ))}
      </ul>
    </section>
  );
}
