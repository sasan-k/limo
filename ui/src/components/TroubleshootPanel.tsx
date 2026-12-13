import { useQuery } from "@tanstack/react-query";
import { Copy, Download, RefreshCw } from "lucide-react";
import { useState } from "react";

import { getText } from "@/api/client";
import { ErrorNote, Loading } from "@/components/Notice";
import { Button } from "@/components/ui/button";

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
      <h3 className="mr-auto text-sm font-semibold">Troubleshooting report</h3>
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

/** The ticket's troubleshooting report: everything recorded about it as one Markdown page (its MR record,
 * merge log, moves, every run with note, error, output and report, resolver incidents, review rounds, its
 * branch), to copy or download and paste into a support chat. Read-only; fetched when opened. */
export function TroubleshootPanel({ project, ticket }: { project: string; ticket: string }) {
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
    <section
      aria-label="troubleshooting report"
      className="flex flex-col gap-2 rounded-xl border border-border p-3"
    >
      <Bar ticket={ticket} text={text} fetching={report.isFetching} onRefresh={() => void report.refetch()} />
      <p className="text-muted-foreground text-xs">
        Everything Limo recorded about this ticket, as one page. Copy it into a chat with Claude to find what
        is wrong. Opening it starts nothing.
      </p>
      {report.isPending && <Loading label="Collecting" />}
      {report.isError && <ErrorNote message={report.error.message} />}
      {text && (
        <pre className="bg-muted max-h-96 overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap">
          {text}
        </pre>
      )}
    </section>
  );
}
