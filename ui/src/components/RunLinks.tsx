const LINK = "text-foreground underline decoration-primary decoration-2";

/** Links to one stage run's log (its tool calls) and its report, each in a new tab (REQ-77). */
export function RunLinks({ runId }: { runId: string }) {
  const base = `/api/runs/${encodeURIComponent(runId)}`;
  return (
    <div className="flex gap-3">
      <a className={LINK} href={`${base}/tool-calls`} target="_blank" rel="noreferrer">
        Run log
      </a>
      <a className={LINK} href={`${base}/report`} target="_blank" rel="noreferrer">
        Report
      </a>
    </div>
  );
}
