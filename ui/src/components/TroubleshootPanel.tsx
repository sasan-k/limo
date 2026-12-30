import { useQuery } from "@tanstack/react-query";
import { Copy, Download, LoaderCircle, RefreshCw, Stethoscope } from "lucide-react";
import { useState } from "react";

import { getText } from "@/api/client";
import { diagnosing, useDiagnose, useDiagnosis } from "@/api/troubleshoot";
import type { Run } from "@/api/types";
import { Fold } from "@/components/Fold";
import { AuditReport } from "@/components/AuditReport";
import { ErrorNote, Loading } from "@/components/Notice";
import { RichText } from "@/components/RichText";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { formatShortTime, formatUsd } from "@/lib/format";

/** Save `text` as a file the browser downloads. */
function download(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/** Its title, Copy, Download and Refresh. */
function Bar(props: { ticket: string; text: string; fetching: boolean; onRefresh: () => void }) {
  const { ticket, text } = props;
  const [copied, setCopied] = useState(false);
  const copy = () =>
    void navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    });
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-muted-foreground mr-auto text-xs">
        What the troubleshooter starts from, to copy into a chat too.
      </span>
      <Button size="sm" variant="outline" disabled={!text} onClick={copy}>
        <Copy aria-hidden /> {copied ? "Copied" : "Copy"}
      </Button>
      <Button
        size="sm"
        variant="outline"
        disabled={!text}
        onClick={() => download(`${ticket}-troubleshoot.md`, text)}
      >
        <Download aria-hidden /> Download
      </Button>
      <Button size="icon" variant="ghost" aria-label="Refresh report" onClick={props.onRefresh}>
        <RefreshCw aria-hidden className={props.fetching ? "motion-safe:animate-spin" : undefined} />
      </Button>
    </div>
  );
}

/** The raw records: everything Limo recorded about the ticket as one Markdown page (its MR record, merge
 * log, moves, every run with note, error, output and report, resolver incidents, review rounds, its branch),
 * to copy or download. Read-only; fetched when its fold opens. */
function Records({ project, ticket }: { project: string; ticket: string }) {
  const report = useQuery({
    queryKey: ["troubleshoot", project, ticket],
    queryFn: () =>
      getText(
        `/api/projects/${encodeURIComponent(project)}/board/${encodeURIComponent(ticket)}/troubleshoot`,
      ),
    staleTime: 0,
  });
  const text = report.data ?? "";
  return (
    <div className="flex flex-col gap-2 pt-2">
      <Bar ticket={ticket} text={text} fetching={report.isFetching} onRefresh={() => void report.refetch()} />
      {report.isPending && <Loading label="Collecting" />}
      {report.isError && <ErrorNote message={report.error.message} />}
      {text && (
        <pre className="bg-muted max-h-96 overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap">
          {text}
        </pre>
      )}
    </div>
  );
}

const ABOUT =
  "Run audit starts the troubleshooter agent. It reads everything Limo recorded about this ticket, its token " +
  "use, the MR as the code host shows it now, the branch, Limo's database and Limo's own code, then writes " +
  "what caused the round trips, the spend or the stall: a plain account for you and the cause, evidence and " +
  "exact changes (in the project or in Limo) for an agent. It changes nothing and costs tokens.";

function RunLine({ run }: { run: Run }) {
  return (
    <p data-testid="diagnose-run" className="text-muted-foreground flex flex-wrap items-center gap-2 text-xs">
      <StatusBadge kind="run" status={run.status} /> troubleshooter · {run.model} ·{" "}
      {formatShortTime(run.created_at)}
      {run.cost && ` · ${formatUsd(run.cost)}`}
      {run.status === "failed" && <span className="text-tone-danger-fg wrap-anywhere">{run.error}</span>}
    </p>
  );
}

function DiagnoseButton(props: { busy: boolean; again: boolean; onClick: () => void }) {
  return (
    <Button size="sm" disabled={props.busy} onClick={props.onClick}>
      {props.busy ? <LoaderCircle aria-hidden className="animate-spin" /> : <Stethoscope aria-hidden />}
      {props.busy ? "Auditing…" : props.again ? "Audit again" : "Run audit"}
    </Button>
  );
}

/** Troubleshoot: Diagnose (an agent finds why the ticket loops or is stuck and how to fix it) and its latest
 * diagnosis; the raw records it starts from fold below. */
export function TroubleshootPanel({ project, ticket }: { project: string; ticket: string }) {
  const diagnosis = useDiagnosis(project, ticket);
  const diagnose = useDiagnose(project, ticket);
  const run = diagnosis.data?.run;
  const text = diagnosis.data?.text;
  const busy = diagnosing(run) || diagnose.isPending;
  return (
    <section aria-label="troubleshoot" className="flex flex-col gap-3 rounded-xl border border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="mr-auto text-sm font-semibold">Troubleshoot</h3>
        <DiagnoseButton busy={busy} again={Boolean(text)} onClick={() => diagnose.mutate()} />
      </div>
      {diagnose.isError && <ErrorNote message={diagnose.error.message} />}
      {run && <RunLine run={run} />}
      {busy && (
        <p className="text-muted-foreground text-sm">Reading the records, the branch and Limo's code…</p>
      )}
      <div data-testid="diagnosis">
        {text ? (
          <AuditReport text={text} />
        ) : (
          <RichText text={busy ? "" : ABOUT} className="text-sm leading-relaxed" />
        )}
      </div>
      <Fold label="records" title="Records" lazy>
        <Records project={project} ticket={ticket} />
      </Fold>
    </section>
  );
}
