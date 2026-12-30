import { useQuery } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";

import { getJson } from "@/api/client";
import { usePlanWait } from "@/api/replan";
import type { InboxItem, TicketDetail } from "@/api/types";
import { BuildModelPicker } from "@/components/BuildModelPicker";
import { AgentCosts, ticketTotals } from "@/components/TicketSpend";
import { autoMergeText } from "@/components/TicketChips";
import { formatAgo, formatTime, formatTokens, formatTokensShort, formatUsd } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { HUE_SOFT, requirementHue } from "@/lib/hues";
import { TONE_BADGE, TONE_SOLID } from "@/lib/status";
import { firstActivity, formatSpan, lastActivity, ticketHealth } from "@/lib/ticketHealth";
import { cn } from "@/lib/utils";

type Ticket = TicketDetail["ticket"];

function HostBadge(props: { href: string; field: string; className: string; children: React.ReactNode }) {
  return (
    <a
      href={props.href}
      target="_blank"
      rel="noopener noreferrer"
      data-field={props.field}
      className={cn(
        "inline-flex h-[22px] items-center gap-1 rounded-md px-2 text-xs font-medium hover:brightness-95",
        props.className,
      )}
    >
      {props.children}
      <ExternalLink aria-hidden className="size-3 opacity-70" />
    </a>
  );
}

const MR_LOOK: Record<string, string> = {
  open: "bg-tone-progress-bg text-tone-progress-fg",
  merged: "bg-hue-1-bg text-hue-1-fg",
  closed: "bg-muted text-muted-foreground",
};

/** Its issue and PR/MR on the repo host as colored badges, each opening in a new tab. */
function HostLinks({ ticket }: { ticket: Ticket }) {
  const { issue, mr } = ticket;
  const approved = mr?.state === "open" && mr.approved;
  return (
    <>
      {issue && (
        <HostBadge href={issue.url} field="issue" className="bg-hue-7-bg text-hue-7-fg">
          Issue #{issue.number}
        </HostBadge>
      )}
      {mr && (
        <HostBadge
          href={mr.url}
          field="mr"
          className={
            approved ? "bg-tone-success-bg text-tone-success-fg" : (MR_LOOK[mr.state] ?? MR_LOOK.closed!)
          }
        >
          {mr.kind} #{mr.number} · {approved ? "approved" : mr.state}
        </HostBadge>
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

/** When the MR was last checked and what that check decided (the newest `check` line of the merge log). */
function LastCheck({ detail: d, now }: { detail: TicketDetail; now: number }) {
  if (d.ticket.mr?.state !== "open") return null;
  const checks = d.merge_log.filter((e) => e.kind === "check");
  if (!checks.length) return null;
  const last = checks.reduce((a, b) => (Date.parse(b.last_at) > Date.parse(a.last_at) ? b : a));
  const count = last.tries > 1 ? ` (the same on ${last.tries} checks since ${formatAgo(last.at, now)})` : "";
  return (
    <p data-field="last-check" className="text-muted-foreground text-xs break-words">
      <span title={formatTime(last.last_at)}>Last MR check {formatAgo(last.last_at, now)}</span>: {last.text}
      {count}
    </p>
  );
}

/** What the latest MR check decided about handing the MR to the resolver: why not, or that it did. */
function ResolverWatch({ detail: d, now }: { detail: TicketDetail; now: number }) {
  if (d.ticket.mr?.state !== "open" || !d.resolver_watch) return null;
  const at = d.resolver_watch_at;
  return (
    <p data-field="resolver-watch" className="text-muted-foreground text-xs break-words">
      <span title={at ? formatTime(at) : undefined}>Resolver{at ? ` (${formatAgo(at, now)})` : ""}</span>:{" "}
      {d.resolver_watch}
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
  const { micros, tokens, tools } = ticketTotals(d.runs, d.other_spend);
  const cost = micros / 1e6;
  const quiet = [...loopParts(d), `${tools} tool calls`, ...timeParts(d, now)];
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
      <AgentCosts runs={d.runs} other={d.other_spend} />
    </div>
  );
}

/** Id, requirement, status, issue and MR as colored badges. */
function Badges({ ticket }: { ticket: Ticket }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="bg-foreground text-background rounded-md px-2 font-mono text-xs leading-[22px] font-semibold">
        {ticket.id}
      </span>
      <span
        className={cn(
          "rounded-md px-2 font-mono text-xs leading-[22px] font-semibold",
          HUE_SOFT[requirementHue(ticket.requirement)],
        )}
      >
        {ticket.requirement}
      </span>
      <StatusBadge kind="ticket" status={ticket.status} field="status" />
      <HostLinks ticket={ticket} />
    </div>
  );
}

/** The model the ticket builds with, and who picked it; a human may pick another. */
function ModelLine({ project, detail: d }: { project: string; detail: TicketDetail }) {
  if (!d.build_model) return null;
  return (
    <p data-testid="ticket-model" className="flex flex-wrap items-center gap-2 text-sm">
      <span className="text-muted-foreground">Build model</span>
      <BuildModelPicker project={project} ticket={d.ticket.id} value={d.build_model} />
    </p>
  );
}

type OverviewProps = {
  project: string;
  detail: TicketDetail;
  queued: boolean;
  now: number;
  menu?: React.ReactNode;
};

/** How the ticket is doing, with its Inbox item and what its re-plan waits for. */
function useHealth({ project, detail: d, queued, now }: OverviewProps) {
  const inbox = useQuery({ queryKey: ["inbox"], queryFn: () => getJson<InboxItem[]>("/api/inbox") });
  const item = (Array.isArray(inbox.data) ? inbox.data : []).find(
    (i) => i.project === project && i.ticket === d.ticket.id,
  );
  const wait = usePlanWait(project, d.ticket.id, queued && d.replan);
  return ticketHealth(d, item, queued, now, wait.data?.text);
}

/** The top of the ticket details, plain: ids, status and links, the title, one line on how it is doing, then
 * cost and tokens (large) and the rest of the numbers in one quiet line. */
export function TicketOverview(props: OverviewProps) {
  const { detail: d, project } = props;
  const health = useHealth(props);
  return (
    <section aria-label="overview" className="flex flex-col gap-3 pr-10">
      <div className="flex items-start gap-2">
        <h2 className="text-xl leading-snug font-semibold">{d.ticket.title}</h2>
        {props.menu}
      </div>
      <Badges ticket={d.ticket} />
      <ModelLine project={project} detail={d} />
      <p
        data-testid="ticket-health"
        data-tone={health.tone}
        className={cn(
          "flex w-fit items-center gap-2 rounded-md border px-2.5 py-1 text-sm",
          TONE_BADGE[health.tone],
        )}
      >
        <span aria-hidden className={cn("size-2 shrink-0 rounded-full", TONE_SOLID[health.tone])} />
        <span className="font-semibold">{health.label}</span>
        <span>{health.text}</span>
      </p>
      <AutoMergeNote ticket={d.ticket} />
      <LastCheck detail={d} now={props.now} />
      <ResolverWatch detail={d} now={props.now} />
      <Numbers detail={d} now={props.now} />
    </section>
  );
}
