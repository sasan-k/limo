import type { InboxItem, TicketDetail } from "@/api/types";
import { agentName } from "@/lib/agentName";
import type { Tone } from "@/lib/status";

/** No run, no move and no MR check for this long on a ticket that waits on no one: it may be stuck. */
export const STUCK_S = 30 * 60;

export type Health = { tone: Tone; label: string; text: string };

const ms = (iso: string | null | undefined) => (iso ? Date.parse(iso) : Number.NaN);

/** The latest thing that happened to the ticket (a run started or ended, a status move, an MR check). */
export function lastActivity(d: TicketDetail): number | null {
  const times = [
    ...d.runs.flatMap((r) => [ms(r.created_at), ms(r.finished_at)]),
    ...d.moves.map((m) => ms(m.at)),
    ...d.merge_log.map((e) => ms(e.last_at)),
  ].filter(Number.isFinite);
  return times.length ? Math.max(...times) : null;
}

/** When work on the ticket began: its first run or move. */
export function firstActivity(d: TicketDetail): number | null {
  const times = [...d.runs.map((r) => ms(r.created_at)), ...d.moves.map((m) => ms(m.at))].filter(
    Number.isFinite,
  );
  return times.length ? Math.min(...times) : null;
}

/** 45s, 12m, 3h 05m, 2d 4h. */
export function formatSpan(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ${String(m % 60).padStart(2, "0")}m`;
  return `${Math.floor(h / 24)}d ${h % 24}h`;
}

/** One short line per Inbox item kind; the item itself shows under the overview. */
const WAITS_ON_YOU: Record<string, string> = {
  todo: "The agent left something only you can do: see below",
  escalation: "The resolver needs your decision: see below",
  question: "A spec question needs your answer: see below",
  budget: "Its budget ran out: see below",
  approval: "Approve or reject its last stage",
};

const NEXT: Record<string, string> = {
  planned: "Build is next",
  built: "Verify is next",
  verified: "Close is next: it opens the MR",
  qa: "QA is next: it uses the change",
  docs: "Docs is next: it checks the user guide",
};

function idle(d: TicketDetail, now: number): Health {
  const last = lastActivity(d);
  const quiet = last === null ? null : (now - last) / 1000;
  if (quiet !== null && quiet >= STUCK_S)
    return {
      tone: "danger",
      label: "Stuck?",
      text: `Nothing has happened for ${formatSpan(quiet)} and no agent is running. See its latest turn.`,
    };
  return { tone: "info", label: "Moving", text: NEXT[d.ticket.status] ?? "The runner picks it up next" };
}

function onMr(d: TicketDetail): Health | null {
  const mr = d.ticket.mr;
  if (d.ticket.status !== "review" || mr?.state !== "open") return null;
  if (mr.auto_merge === "refused")
    return {
      tone: "warning",
      label: "Merge refused",
      text: "The host refused auto-merge; Limo retries on each check",
    };
  if (mr.approved)
    return mr.auto_merge === "on"
      ? { tone: "success", label: "Approved", text: "The host merges it once its pipeline passes" }
      : {
          tone: "warning",
          label: "Waiting on you",
          text: `${mr.kind} #${mr.number} is approved: a person merges it`,
        };
  return { tone: "info", label: "Waiting on reviewers", text: `${mr.kind} #${mr.number} waits for review` };
}

/** Done, abandoned, or waiting on a person; null otherwise. */
function settled(d: TicketDetail, inbox: InboxItem | undefined): Health | null {
  const { status } = d.ticket;
  if (status === "done") return { tone: "success", label: "Done", text: "Merged and closed" };
  if (status === "abandoned") return { tone: "neutral", label: "Abandoned", text: "No more work on it" };
  if (inbox)
    return { tone: "warning", label: "Waiting on you", text: WAITS_ON_YOU[inbox.kind] ?? "See below" };
  if (status === "awaiting_approval")
    return { tone: "warning", label: "Waiting on you", text: "Approve or reject its last stage" };
  return null;
}

/** An agent at work, dependencies not done, blocked, or not started yet; null otherwise. */
function pending(d: TicketDetail, queued: boolean, planWait: string): Health | null {
  const { status } = d.ticket;
  const active = d.runs.find((r) => r.status === "running" || r.status === "queued");
  if (active) {
    const name = agentName(active.agent);
    const agent = `${name[0]!.toUpperCase()}${name.slice(1)}`;
    return { tone: "progress", label: "Working", text: `${agent} is ${active.status}` };
  }
  if (d.waiting_on.length)
    return { tone: "neutral", label: "Waiting", text: `On ${d.waiting_on.join(", ")}` };
  if (status === "blocked") return { tone: "danger", label: "Blocked", text: "See its latest turn for why" };
  if (status !== "todo") return null;
  if (queued && d.replan)
    return { tone: "info", label: "To re-plan", text: planWait || "The runner plans it again" };
  const batch = d.shared_runs.find((r) => r.status === "running" || r.status === "queued");
  if (batch)
    return { tone: "progress", label: "Working", text: `Plan is ${batch.status}, with other tickets` };
  return queued
    ? { tone: "info", label: "Queued", text: "Press Plan on the Board's planning column" }
    : { tone: "neutral", label: "Not started", text: "Queue it to plan" };
}

/** One line on where the ticket stands: done, waiting on you, an agent at work, waiting on reviewers or
 * dependencies, or quiet for too long (stuck?). `planWait`: what its re-plan waits for. */
export function ticketHealth(
  d: TicketDetail,
  inbox: InboxItem | undefined,
  queued: boolean,
  now: number,
  planWait = "",
): Health {
  return settled(d, inbox) ?? pending(d, queued, planWait) ?? onMr(d) ?? idle(d, now);
}
