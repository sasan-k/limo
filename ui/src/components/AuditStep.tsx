import { LoaderCircle, ScanSearch } from "lucide-react";

import { diagnosing, useDiagnose } from "@/api/troubleshoot";
import type { Diagnosis, Run } from "@/api/types";
import { AuditReport } from "@/components/AuditReport";
import { ErrorNote } from "@/components/Notice";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { formatShortTime, formatUsd } from "@/lib/format";

const ABOUT =
  "Run audit starts an agent that reads everything recorded about this ticket (its runs, the resolver's " +
  "incidents, reviews, token use, the branch and Limo's own code) and explains what caused the extra round " +
  "trips or spend, with changes that would make Limo do better next time. It changes nothing and costs tokens.";

/** The ticket's Audit step shows once an audit is due (3+ builds, 3+ resolver runs or its budget spent) or one
 * has run. */
export function auditShown(d: Diagnosis | undefined): boolean {
  return Boolean(d && (d.due?.length || d.run));
}

/** Why an audit is due, in one line. */
export function dueText(d: Diagnosis | undefined): string {
  return d?.due?.length ? `Due: ${d.due.join(" · ")}` : "Ran on request";
}

function AuditRun({ run }: { run: Run }) {
  return (
    <p className="text-muted-foreground flex flex-wrap items-center gap-2 text-xs">
      <StatusBadge kind="run" status={run.status} /> audit · {run.model} · {formatShortTime(run.created_at)}
      {run.cost && ` · ${formatUsd(run.cost)}`}
      {run.status === "failed" && <span className="text-tone-danger-fg wrap-anywhere">{run.error}</span>}
    </p>
  );
}

function AuditButton(props: { busy: boolean; again: boolean; onClick: () => void }) {
  return (
    <Button size="sm" disabled={props.busy} onClick={props.onClick}>
      {props.busy ? <LoaderCircle aria-hidden className="animate-spin" /> : <ScanSearch aria-hidden />}
      {props.busy ? "Auditing…" : props.again ? "Audit again" : "Run audit"}
    </Button>
  );
}

/** The Audit step opened: why it is due, Run audit, the run, then the report (for you; for an agent folded). */
export function AuditPanel(props: { project: string; ticket: string; diagnosis: Diagnosis | undefined }) {
  const start = useDiagnose(props.project, props.ticket);
  const run = props.diagnosis?.run;
  const text = props.diagnosis?.text;
  const busy = diagnosing(run) || start.isPending;
  return (
    <div data-testid="audit-panel" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-muted-foreground mr-auto text-sm">{dueText(props.diagnosis)}</p>
        <AuditButton busy={busy} again={Boolean(text)} onClick={() => start.mutate()} />
      </div>
      {start.isError && <ErrorNote message={start.error.message} />}
      {run && <AuditRun run={run} />}
      {text && <AuditReport text={text} />}
      {!text && !busy && <p className="text-muted-foreground text-sm">{ABOUT}</p>}
    </div>
  );
}
