import { useQuery } from "@tanstack/react-query";

import { getJson, getText } from "@/api/client";
import { useResolverAudit } from "@/api/resolver";
import type { InboxItem, ToolCall } from "@/api/types";
import { Fold } from "@/components/Fold";
import { ResolverAuditList } from "@/components/ResolverAuditEntry";
import { RichText } from "@/components/RichText";
import { RunLinks } from "@/components/RunLinks";

const FAILED_SHOWN = 8; // the run's last failed or refused tool calls
const ATTEMPTS_SHOWN = 3; // the resolver's latest incidents on the ticket

function runPath(runId: string, rest: string): string {
  return `/api/runs/${encodeURIComponent(runId)}/${rest}`;
}

/** The full report of the run that went wrong (the Inbox shows only its first lines). */
function RunReport({ runId }: { runId: string }) {
  const report = useQuery({
    queryKey: ["run-report", runId],
    queryFn: () => getText(runPath(runId, "report")),
  });
  if (report.isPending) return <p className="text-muted-foreground text-xs">Loading the report…</p>;
  if (report.isError) return <p className="text-muted-foreground text-xs">This run wrote no report.</p>;
  return (
    <RichText
      text={report.data}
      className="bg-muted max-h-96 overflow-y-auto rounded-md p-3 font-mono text-xs leading-relaxed"
    />
  );
}

/** The run's last commands and reads that failed or were refused, with their error. */
function FailedCalls({ runId }: { runId: string }) {
  const calls = useQuery({
    queryKey: ["run-tool-calls", runId],
    queryFn: () => getJson<ToolCall[]>(runPath(runId, "tool-calls")),
  });
  const failed = (calls.data ?? []).filter((c) => c.status !== "ok").slice(-FAILED_SHOWN);
  if (calls.isPending) return null;
  if (failed.length === 0) return <p className="text-muted-foreground text-xs">No failed commands.</p>;
  return (
    <ul className="flex flex-col gap-2">
      {failed.map((c) => (
        <li key={c.seq} className="flex flex-col gap-0.5">
          <code className="text-xs font-semibold break-all">
            {c.name}: {c.target}
          </code>
          <span className="text-muted-foreground font-mono text-xs break-all whitespace-pre-wrap">
            {c.summary}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** What the resolver already tried on the ticket: its latest diagnoses, notes and their outcome. */
function Attempts({ project, ticket }: { project: string; ticket: string }) {
  const audit = useResolverAudit(project, ticket);
  const entries = (audit.data ?? []).slice(0, ATTEMPTS_SHOWN);
  if (entries.length === 0) return <p className="text-muted-foreground text-xs">The resolver has not run.</p>;
  return <ResolverAuditList entries={entries} />;
}

/** On an escalation: why the stage got stuck, in full, so the human can see the challenge and help. */
export function EscalationDetails({ item }: { item: InboxItem }) {
  if (item.kind !== "escalation" || !item.ticket) return null;
  return (
    <div className="flex flex-col gap-3">
      {item.run_id && (
        <>
          <Fold label="stop report" title="Stop report" open>
            <RunReport runId={item.run_id} />
            <RunLinks runId={item.run_id} />
          </Fold>
          <Fold label="failed commands" title="Failed commands">
            <FailedCalls runId={item.run_id} />
          </Fold>
        </>
      )}
      <Fold label="resolver attempts" title="What the resolver tried">
        <Attempts project={item.project} ticket={item.ticket} />
      </Fold>
    </div>
  );
}
