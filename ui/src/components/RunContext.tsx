import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { getJson } from "@/api/client";
import type { ContextReport, SessionContext, ToolRead } from "@/api/types";
import { formatTokensShort } from "@/lib/format";

const CELL = "px-2 py-1 text-left font-normal";

/** Context sent on each turn of one session, as bars scaled to the session's largest turn. */
function TurnBars({ session }: { session: SessionContext }) {
  const max = Math.max(1, ...session.turns.map((t) => t.context_tokens));
  return (
    <div
      role="img"
      aria-label={`context per turn, session ${session.session}`}
      className="flex h-12 items-end gap-px"
    >
      {session.turns.map((t) => (
        <span
          key={t.turn}
          title={`turn ${t.turn}: ${t.context_tokens.toLocaleString("en-US")} tokens`}
          className="bg-hue-4-solid min-w-0.5 flex-1 rounded-t-sm"
          style={{ height: `${Math.max(4, (t.context_tokens / max) * 100)}%` }}
        />
      ))}
    </div>
  );
}

function Session({ session }: { session: SessionContext }) {
  return (
    <div className="flex flex-col gap-1">
      <p>
        Session {session.session}: {session.turns.length} turns · fixed part{" "}
        {formatTokensShort(session.first_context_tokens)} tokens (skill{" "}
        {formatTokensShort(session.system_prompt_chars)} chars, tool specs{" "}
        {formatTokensShort(session.tools_chars)} chars, task {session.task_chars} chars)
      </p>
      <TurnBars session={session} />
    </div>
  );
}

function Reads({ reads }: { reads: ToolRead[] }) {
  return (
    <table className="w-full text-xs">
      <caption className="text-muted-foreground text-left">Biggest reads by tokens re-sent</caption>
      <thead>
        <tr className="text-muted-foreground">
          <th className={CELL}>≈ re-sent</th>
          <th className={CELL}>tool</th>
          <th className={CELL}>target</th>
          <th className={CELL}>size × later turns</th>
        </tr>
      </thead>
      <tbody className="font-mono">
        {reads.map((r) => (
          <tr key={`${r.session}-${r.turn}-${r.target}`} className="border-t border-border">
            <td className={CELL}>{formatTokensShort(r.resent_tokens)}</td>
            <td className={CELL}>{r.tool}</td>
            <td className={`${CELL} max-w-64 truncate`} title={r.target}>
              {r.target}
            </td>
            <td className={CELL}>{`${formatTokensShort(r.chars)} chars × ${r.resent_turns}`}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Report({ report }: { report: ContextReport }) {
  return (
    <div className="flex flex-col gap-3 text-xs">
      <p>
        Sent {formatTokensShort(report.sent_tokens)} tokens over all turns · output{" "}
        {formatTokensShort(report.output_tokens)}
      </p>
      {report.sessions.map((s) => (
        <Session key={s.session} session={s} />
      ))}
      {report.top_reads.length > 0 && <Reads reads={report.top_reads} />}
      {report.repeats.length > 0 && (
        <ul aria-label="read more than once" className="font-mono">
          {report.repeats.map((r) => (
            <li key={`${r.tool}-${r.target}`}>{`${r.count}× ${r.tool} ${r.target}`}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Body({ runId }: { runId: string }) {
  const report = useQuery({
    queryKey: ["run-context", runId],
    queryFn: () => getJson<ContextReport>(`/api/runs/${encodeURIComponent(runId)}/context`),
    retry: false,
  });
  if (report.isPending) return <p className="text-muted-foreground text-xs">Loading…</p>;
  if (report.isError)
    return (
      <p className="text-muted-foreground text-xs">
        Not recorded: this run ran while transcripts were off, or its transcript was pruned.
      </p>
    );
  return <Report report={report.data} />;
}

/** What filled one run's context, from its context-audit transcript; loaded when opened. */
export function RunContext({ runId }: { runId: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="text-muted-foreground hover:text-foreground cursor-pointer text-xs">
        Context
      </summary>
      <div className="mt-2">{open && <Body runId={runId} />}</div>
    </details>
  );
}
