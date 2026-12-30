import { LoaderCircle, ScanSearch } from "lucide-react";

import { useAnalyze, useAuditAnalysis } from "@/api/tokenAudit";
import type { Run } from "@/api/types";
import { AuditReport } from "@/components/AuditReport";
import { RichText } from "@/components/RichText";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { formatUsd } from "@/lib/format";

const ABOUT =
  "Analyze starts the auditor agent: for each high-cost run it reads the run's turns, the plan, the reports and " +
  "the agent's prompt, and writes the root cause and what to change. It is an agent run and costs tokens.";

function RunLine({ run }: { run: Run }) {
  return (
    <p className="text-muted-foreground flex flex-wrap items-center gap-2 text-xs">
      <StatusBadge kind="run" status={run.status} /> auditor · {run.model}
      {run.cost && ` · ${formatUsd(run.cost)}`}
      {run.status === "failed" && <span className="text-tone-danger-fg wrap-anywhere">{run.error}</span>}
    </p>
  );
}

function AnalyzeButton(props: { busy: boolean; again: boolean; onClick: () => void }) {
  return (
    <Button size="sm" disabled={props.busy} onClick={props.onClick}>
      {props.busy ? <LoaderCircle aria-hidden className="animate-spin" /> : <ScanSearch aria-hidden />}
      {props.busy ? "Analyzing…" : props.again ? "Analyze again" : "Analyze"}
    </Button>
  );
}

function isActive(run: Run | null | undefined): boolean {
  return run?.status === "queued" || run?.status === "running";
}

/** The auditor agent's causes and fixes for the scope, and Analyze to (re)write them. */
export function AuditAnalysis({ project, scope }: { project: string; scope: string }) {
  const analysis = useAuditAnalysis(project, scope);
  const analyze = useAnalyze(project, scope);
  const run = analysis.data?.run;
  const report = analysis.data?.report;
  return (
    <section className="bg-card flex flex-col gap-3 rounded-lg p-4 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">Auditor's analysis: causes and fixes</h2>
        <AnalyzeButton
          busy={isActive(run) || analyze.isPending}
          again={Boolean(report)}
          onClick={() => analyze.mutate()}
        />
      </div>
      {analyze.isError && <p className="text-tone-danger-fg text-sm">{analyze.error.message}</p>}
      {run && <RunLine run={run} />}
      {report ? <AuditReport text={report} /> : <RichText text={ABOUT} className="text-sm leading-relaxed" />}
    </section>
  );
}
