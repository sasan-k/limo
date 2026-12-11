import { useQuery } from "@tanstack/react-query";
import {
  CircleDot,
  Clock,
  Coins,
  Cpu,
  ExternalLink,
  GitMerge,
  GitPullRequest,
  MessagesSquare,
  RotateCcw,
  Timer,
} from "lucide-react";

import { getJson } from "@/api/client";
import type { InboxItem, TicketDetail } from "@/api/types";
import { StatusBadge } from "@/components/StatusBadge";
import { autoMergeText } from "@/components/TicketCard";
import { formatTokens, formatTokensShort, formatUsd, totalTokens } from "@/lib/format";
import { HUE_SOFT, requirementHue, type Hue } from "@/lib/hues";
import { TONE_BADGE, TONE_SOLID, type Tone } from "@/lib/status";
import { firstActivity, formatSpan, lastActivity, ticketHealth } from "@/lib/ticketHealth";
import { cn } from "@/lib/utils";

type Ticket = TicketDetail["ticket"];

function Pill(props: { href: string; field: string; className: string; children: React.ReactNode }) {
  return (
    <a
      href={props.href}
      target="_blank"
      rel="noopener noreferrer"
      data-field={props.field}
      className={cn(
        "inline-flex h-7 items-center gap-1.5 rounded-full px-3 text-xs font-semibold shadow-xs transition hover:brightness-95",
        props.className,
      )}
    >
      {props.children}
      <ExternalLink aria-hidden className="size-3 opacity-70" />
    </a>
  );
}

const MR_PILL: Record<string, string> = {
  open: "bg-tone-progress-bg text-tone-progress-fg",
  merged: "bg-hue-1-bg text-hue-1-fg",
  closed: "bg-muted text-muted-foreground",
};

/** Its issue and PR/MR on the repo host as pills, each opening in a new tab. */
function HostPills({ ticket }: { ticket: Ticket }) {
  const { issue, mr } = ticket;
  return (
    <>
      {issue && (
        <Pill href={issue.url} field="issue" className="bg-hue-7-bg text-hue-7-fg">
          <CircleDot aria-hidden className="size-3.5" />
          Issue #{issue.number}
        </Pill>
      )}
      {mr && (
        <Pill
          href={mr.url}
          field="mr"
          className={
            mr.state === "open" && mr.approved
              ? "bg-tone-success-bg text-tone-success-fg"
              : (MR_PILL[mr.state] ?? MR_PILL.closed!)
          }
        >
          {mr.state === "merged" ? (
            <GitMerge aria-hidden className="size-3.5" />
          ) : (
            <GitPullRequest aria-hidden className="size-3.5" />
          )}
          {mr.kind} #{mr.number} · {mr.state === "open" && mr.approved ? "approved" : mr.state}
        </Pill>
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
        "flex items-start gap-1.5 text-xs",
        mr.auto_merge === "refused" ? "text-tone-warning-fg" : "text-muted-foreground",
      )}
    >
      <GitMerge aria-hidden className="mt-0.5 size-3.5 shrink-0" />
      <span className="break-words">{autoMergeText(mr)}</span>
    </p>
  );
}

function HealthLine({ tone, label, text }: { tone: Tone; label: string; text: string }) {
  return (
    <p
      data-testid="ticket-health"
      data-tone={tone}
      className={cn("flex items-center gap-2 rounded-xl border px-3 py-2 text-sm", TONE_BADGE[tone])}
    >
      <span className="relative flex size-2.5 shrink-0">
        {(tone === "progress" || tone === "warning" || tone === "danger") && (
          <span
            aria-hidden
            className={cn(
              "absolute inline-flex size-full rounded-full opacity-60 motion-safe:animate-ping",
              TONE_SOLID[tone],
            )}
          />
        )}
        <span aria-hidden className={cn("relative inline-flex size-2.5 rounded-full", TONE_SOLID[tone])} />
      </span>
      <span className="font-semibold">{label}</span>
      <span>{text}</span>
    </p>
  );
}

function Tile(props: {
  label: string;
  value: string;
  note?: string;
  title?: string;
  hue: Hue;
  icon: typeof Coins;
  warn?: boolean;
}) {
  const Icon = props.icon;
  return (
    <div
      data-testid={`tile-${props.label.toLowerCase().replace(/\s+/g, "-")}`}
      title={props.title}
      className={cn(
        "flex min-w-0 flex-col gap-0.5 rounded-xl p-3 shadow-xs ring-1 ring-black/5",
        props.warn ? "bg-tone-warning-bg text-tone-warning-fg" : HUE_SOFT[props.hue],
      )}
    >
      <span className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wide uppercase">
        <Icon aria-hidden className="size-3.5" />
        {props.label}
      </span>
      <span className="truncate font-mono text-xl font-bold tabular-nums">{props.value}</span>
      {props.note && <span className="truncate text-xs">{props.note}</span>}
    </div>
  );
}

function SpendTiles({ detail: d }: { detail: TicketDetail }) {
  const cost = d.runs.reduce((t, r) => t + Number(r.cost ?? 0), 0);
  const tokens = d.runs.reduce((t, r) => t + totalTokens(r), 0);
  const runs = d.runs.length;
  return (
    <>
      <Tile
        label="Cost"
        value={formatUsd(String(cost))}
        note={`${runs} ${runs === 1 ? "run" : "runs"}`}
        hue={8}
        icon={Coins}
      />
      <Tile
        label="Tokens"
        value={formatTokensShort(tokens)}
        title={formatTokens(tokens)}
        note="all runs"
        hue={4}
        icon={Cpu}
      />
    </>
  );
}

function LoopTiles({ detail: d }: { detail: TicketDetail }) {
  const { plan_tries, build_tries } = d.ticket;
  const rounds = d.review_rounds ?? 0;
  const limit = d.review_round_limit ?? 0;
  return (
    <>
      <Tile
        label="Review rounds"
        value={limit ? `${rounds} / ${limit}` : String(rounds)}
        note={rounds === 0 ? "no comments yet" : "with comments"}
        hue={2}
        icon={MessagesSquare}
        warn={limit > 0 && rounds > 0 && rounds >= limit - 1}
      />
      <Tile
        label="Tries"
        value={`${plan_tries} · ${build_tries}`}
        note="plan · build"
        hue={3}
        icon={RotateCcw}
        warn={plan_tries > 1 || build_tries > 1}
      />
    </>
  );
}

function TimeTiles({ detail: d, now }: { detail: TicketDetail; now: number }) {
  const first = firstActivity(d);
  const last = lastActivity(d);
  const finished = d.ticket.status === "done" || d.ticket.status === "abandoned";
  const end = finished && last !== null ? last : now;
  const span = (from: number | null, to: number) => (from === null ? "—" : formatSpan((to - from) / 1000));
  return (
    <>
      <Tile
        label="Age"
        value={span(first, end)}
        note={finished ? "start to finish" : "since first run"}
        hue={5}
        icon={Timer}
      />
      <Tile label="Last activity" value={span(last, now)} note="ago" hue={6} icon={Clock} />
    </>
  );
}

function Tiles({ detail, now }: { detail: TicketDetail; now: number }) {
  return (
    <div className="grid grid-cols-2 gap-2 @md:grid-cols-3 @4xl:grid-cols-6">
      <SpendTiles detail={detail} />
      <LoopTiles detail={detail} />
      <TimeTiles detail={detail} now={now} />
    </div>
  );
}

/** The top of the ticket details: ids, status, host links, a one-line health verdict and the key numbers
 * (cost, tokens, review rounds, tries, age, last activity). */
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
    <section
      aria-label="overview"
      className="@container from-hue-4-bg via-background to-hue-1-bg flex flex-col gap-3 rounded-2xl bg-linear-to-br p-4 shadow-sm ring-1 ring-border"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="bg-foreground text-background rounded-full px-2.5 font-mono text-xs leading-6 font-semibold">
          {d.ticket.id}
        </span>
        <span
          className={cn(
            "rounded-full px-2.5 font-mono text-xs leading-6 font-semibold",
            HUE_SOFT[requirementHue(d.ticket.requirement)],
          )}
        >
          {d.ticket.requirement}
        </span>
        <StatusBadge kind="ticket" status={d.ticket.status} field="status" />
        <HostPills ticket={d.ticket} />
      </div>
      <h2 className="text-xl leading-snug font-semibold">{d.ticket.title}</h2>
      <AutoMergeNote ticket={d.ticket} />
      <HealthLine {...health} />
      <Tiles detail={d} now={props.now} />
    </section>
  );
}
