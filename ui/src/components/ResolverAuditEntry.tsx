import type { ReactNode } from "react";

import type { AuditRun, ResolverAudit } from "@/api/types";
import { RunLinks } from "@/components/RunLinks";
import { formatTime, formatUsd, statusLabel } from "@/lib/format";
import { TONE_BADGE, type Tone } from "@/lib/status";
import { cn } from "@/lib/utils";

const OUTCOME: Record<ResolverAudit["outcome"], { label: string; tone: Tone }> = {
  running: { label: "resolving", tone: "progress" },
  applied: { label: "applied", tone: "success" },
  suggested: { label: "suggested, waiting for you", tone: "warning" },
  escalated: { label: "escalated to you", tone: "warning" },
  sent_to_you: { label: "sent to you", tone: "warning" },
  failed: { label: "could not act", tone: "danger" },
  replied: { label: "you replied", tone: "info" },
};

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[7rem_1fr] gap-2">
      <dt className="text-muted-foreground text-xs font-medium tracking-wide uppercase">{label}</dt>
      <dd className="flex min-w-0 flex-col gap-1 text-sm break-words">{children}</dd>
    </div>
  );
}

function runLine(run: AuditRun): string {
  const parts = [`${run.agent} run`, run.args ? `(${run.args})` : "", statusLabel(run.status), run.model];
  if (run.cost) parts.push(formatUsd(run.cost));
  return parts.filter(Boolean).join(" · ");
}

function Why({ entry }: { entry: ResolverAudit }) {
  const stage = entry.stage_run;
  return (
    <Row label="Why">
      <span>{entry.why}</span>
      {entry.ticket_status && (
        <span className="text-muted-foreground text-xs">ticket was {statusLabel(entry.ticket_status)}</span>
      )}
      {stage && <span className="text-muted-foreground text-xs">{runLine(stage)}</span>}
      {stage?.error && <span className="text-tone-danger-fg text-xs">{stage.error}</span>}
    </Row>
  );
}

function Resolver({ entry }: { entry: ResolverAudit }) {
  const run = entry.resolver_run;
  return (
    <Row label="Resolver">
      {run ? (
        <>
          <span className="text-xs">{runLine(run)}</span>
          {entry.diagnosis && (
            <span>
              Diagnosis <b>{entry.diagnosis}</b>
              {entry.confidence && ` · confidence ${entry.confidence}`}
            </span>
          )}
          {entry.reasoning && <span className="text-muted-foreground">{entry.reasoning}</span>}
          {entry.action && <code className="bg-muted rounded-md p-2 font-mono text-xs">{entry.action}</code>}
          <RunLinks runId={run.id} />
        </>
      ) : (
        <span className="text-muted-foreground">No resolver run.</span>
      )}
    </Row>
  );
}

function Result({ entry }: { entry: ResolverAudit }) {
  return (
    <Row label="Result">
      <span>{entry.outcome_text}</span>
      {entry.detail && <span className="text-muted-foreground text-xs">{entry.detail}</span>}
      {entry.moves.map((m, i) => (
        <span key={`${m.at}-${i}`} data-field="audit-move" className="text-xs">
          <b>
            {statusLabel(m.from_status)} → {statusLabel(m.to_status)}
          </b>{" "}
          <span className="text-muted-foreground">
            {formatTime(m.at)} · {m.reason}
          </span>
        </span>
      ))}
    </Row>
  );
}

const DECIDED: Record<string, string> = {
  rule: "decided by a rule (no model)",
  triage: "decided by triage",
  resolver: "decided by the resolver",
  human: "decided by you",
};

/** Who decided, and for a triage whether it held (no new feedback since) or the feedback came back. */
function DecidedBy({ entry }: { entry: ResolverAudit }) {
  const by = entry.decided_by ? DECIDED[entry.decided_by] : null;
  const held = entry.came_back === false ? "held" : entry.came_back ? "feedback came back" : null;
  if (!by && !held) return null;
  return (
    <span data-field="decided-by" className="text-muted-foreground text-xs">
      {[by, held].filter(Boolean).join(" · ")}
    </span>
  );
}

/** One incident: why the ticket went to the resolver, who sent it, what the resolver did, and the result. */
export function ResolverAuditEntry({ entry }: { entry: ResolverAudit }) {
  const look = OUTCOME[entry.outcome];
  return (
    <article
      aria-label={`${entry.ticket} incident ${entry.k}`}
      className="bg-card flex flex-col gap-3 rounded-lg p-4 shadow-xs"
    >
      <header className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-sm font-semibold">
          {entry.ticket} #{entry.k}
        </span>
        <span className="text-muted-foreground text-xs">{formatTime(entry.opened_at || null)}</span>
        <span className={cn("rounded-full border px-2 text-xs leading-5", TONE_BADGE[look.tone])}>
          {look.label}
        </span>
        <DecidedBy entry={entry} />
      </header>
      <dl className="flex flex-col gap-2">
        <Why entry={entry} />
        <Row label="Sent by">
          <span>{entry.sent_by_text}</span>
          {entry.reply && <q className="text-muted-foreground">{entry.reply}</q>}
        </Row>
        <Resolver entry={entry} />
        <Result entry={entry} />
        {(entry.bundle || entry.report) && (
          <Row label="Files">
            {[entry.bundle, entry.report].filter(Boolean).map((f) => (
              <span key={f} className="font-mono text-xs">
                {f}
              </span>
            ))}
          </Row>
        )}
      </dl>
    </article>
  );
}

/** A list of audit entries, or a line saying there are none. */
export function ResolverAuditList({ entries }: { entries: ResolverAudit[] }) {
  if (entries.length === 0)
    return <p className="text-muted-foreground text-sm">The resolver has not been called.</p>;
  return (
    <div className="flex flex-col gap-3">
      {entries.map((e) => (
        <ResolverAuditEntry key={e.id} entry={e} />
      ))}
    </div>
  );
}
