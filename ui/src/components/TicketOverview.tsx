import { useQuery } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";

import { getJson } from "@/api/client";
import type { InboxItem, TicketDetail } from "@/api/types";
import { autoMergeText } from "@/components/TicketCard";
import { formatTokens, formatTokensShort, formatUsd, statusLabel, totalTokens } from "@/lib/format";
import { TONE_SOLID, TONE_TEXT } from "@/lib/status";
import { firstActivity, formatSpan, lastActivity, ticketHealth } from "@/lib/ticketHealth";
import { cn } from "@/lib/utils";

type Ticket = TicketDetail["ticket"];

function HostLink(props: { href: string; field: string; children: React.ReactNode }) {
  return (
    <a
      href={props.href}
      target="_blank"
      rel="noopener noreferrer"
      data-field={props.field}
      className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1 underline-offset-2 hover:underline"
    >
      {props.children}
      <ExternalLink aria-hidden className="size-3" />
    </a>
  );
}

/** Its issue and PR/MR on the repo host as plain links, each opening in a new tab. */
function HostLinks({ ticket }: { ticket: Ticket }) {
  const { issue, mr } = ticket;
  return (
    <>
      {issue && (
        <HostLink href={issue.url} field="issue">
          Issue #{issue.number}
        </HostLink>
      )}
      {mr && (
        <HostLink href={mr.url} field="mr">
          {mr.kind} #{mr.number} · {mr.state === "open" && mr.approved ? "approved" : mr.state}
        </HostLink>
      )}
    </>
  );
}

/** What auto-merge is doing for the open PR/MR; a refusal shows the host's reason. */
function AutoMergeNote({ ticket }: { ticket: Ticket }) {
  const mr = ticket.mr;
  if (mr?.state !== "open") return null;
  return (
    <p
      data-field="auto-merge"
      className={cn(
        "text-xs break-words",
        mr.auto_merge === "refused" ? "text-tone-warning-fg" : "text-muted-foreground",
      )}
    >
      {autoMergeText(mr)}
    </p>
  );
}

/** The loop's counts: turns, review rounds, repeated plans and builds. */
function loopParts(d: TicketDetail): string[] {
  const rounds = d.review_rounds ?? 0;
  const limit = d.review_round_limit ?? 0;
  const { plan_tries, build_tries } = d.ticket;
  const parts = [`${d.runs.length} ${d.runs.length === 1 ? "turn" : "turns"}`];
  if (rounds > 0 || limit > 0) parts.push(`review rounds ${limit ? `${rounds} of ${limit}` : rounds}`);
  if (plan_tries > 1) parts.push(`planned ${plan_tries}×`);
  if (build_tries > 1) parts.push(`built ${build_tries}×`);
  return parts;
}

/** How long it has taken, and how long since anything happened (while not finished). */
function timeParts(d: TicketDetail, now: number): string[] {
  const first = firstActivity(d);
  const last = lastActivity(d);
  const finished = d.ticket.status === "done" || d.ticket.status === "abandoned";
  const end = finished && last !== null ? last : now;
  const parts: string[] = [];
  if (first !== null) parts.push(`${finished ? "took" : "age"} ${formatSpan((end - first) / 1000)}`);
  if (last !== null && !finished) parts.push(`last activity ${formatSpan((now - last) / 1000)} ago`);
  return parts;
}

/** Cost and tokens big and bold; the rest as one quiet line. */
function Numbers({ detail: d, now }: { detail: TicketDetail; now: number }) {
  const cost = d.runs.reduce((t, r) => t + Number(r.cost ?? 0), 0);
  const tokens = d.runs.reduce((t, r) => t + totalTokens(r), 0);
  const quiet = [...loopParts(d), ...timeParts(d, now)];
  return (
    <div className="flex flex-col gap-1">
      <p className="flex flex-wrap items-baseline gap-x-6">
        <span data-testid="ticket-cost" className="font-mono text-3xl font-bold tabular-nums">
          {formatUsd(String(cost))}
        </span>
        <span
          data-testid="ticket-tokens"
          title={formatTokens(tokens)}
          className="font-mono text-xl font-semibold tabular-nums"
        >
          {formatTokensShort(tokens)}
          <span className="text-muted-foreground ml-1 font-sans text-sm font-normal">tokens</span>
        </span>
      </p>
      <p data-testid="ticket-numbers" className="text-muted-foreground text-sm">
        {quiet.join(" · ")}
      </p>
    </div>
  );
}

/** The top of the ticket details, plain: ids, status and links, the title, one line on how it is doing, then
 * cost and tokens (large) and the rest of the numbers in one quiet line. */
export function TicketOverview(props: {
  project: string;
  detail: TicketDetail;
  queued: boolean;
  now: number;
}) {
  const { detail: d, project } = props;
  const inbox = useQuery({ queryKey: ["inbox"], queryFn: () => getJson<InboxItem[]>("/api/inbox") });
  const item = (Array.isArray(inbox.data) ? inbox.data : []).find(
    (i) => i.project === project && i.ticket === d.ticket.id,
  );
  const health = ticketHealth(d, item, props.queued, props.now);
  return (
    <section aria-label="overview" className="flex flex-col gap-3 pr-10">
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <span className="font-mono font-semibold">{d.ticket.id}</span>
        <span className="text-muted-foreground font-mono">{d.ticket.requirement}</span>
        <span data-field="status" className="font-medium capitalize">
          {statusLabel(d.ticket.status)}
        </span>
        <HostLinks ticket={d.ticket} />
      </p>
      <h2 className="text-xl leading-snug font-semibold">{d.ticket.title}</h2>
      <p data-testid="ticket-health" data-tone={health.tone} className="flex items-baseline gap-2 text-sm">
        <span
          aria-hidden
          className={cn("size-2 shrink-0 translate-y-[-1px] rounded-full", TONE_SOLID[health.tone])}
        />
        <span className={cn("font-semibold", TONE_TEXT[health.tone])}>{health.label}</span>
        <span>{health.text}</span>
      </p>
      <AutoMergeNote ticket={d.ticket} />
      <Numbers detail={d} now={props.now} />
    </section>
  );
}
