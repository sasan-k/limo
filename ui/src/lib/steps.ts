import type { MrLogEntry, TicketDetail } from "@/api/types";
import type { Tone } from "@/lib/status";
import { approvalSteps, feedbackSteps, phrases, typedFeedback } from "@/lib/stepFeedback";
import type { Turn } from "@/lib/turns";

type Mr = NonNullable<TicketDetail["ticket"]["mr"]>;

type Base = { key: string; title: string; headline: string; tone: Tone; at: string | null };

/** What came back from the MR: review comments, a red pipeline, conflicts, an approval. */
export type FeedbackSort = "comments" | "ci" | "conflict" | "approved" | "withdrawn" | "other";

/** One step of the ticket's story, in order of time: it was ticketed, each run (a turn), each push to its
 * MR/PR (opened, then updated), each piece of feedback, the merge and the close. A push or a feedback step
 * holds the merge-log lines that came after it, up to the next one; its headline says what they did. */
export type Step =
  | (Base & { kind: "ticketed" })
  | (Base & { kind: "run"; turn: Turn })
  | (Base & { kind: "feedback"; sort: FeedbackSort; comments: string | null; log: MrLogEntry[] })
  | (Base & { kind: "mr"; mr: Mr; log: MrLogEntry[]; latest: boolean })
  | (Base & { kind: "merged"; mr: Mr })
  | (Base & { kind: "closed" });

/** The first sentence (or line) of a text, at most ~140 characters. */
export function firstSentence(text: string | null | undefined): string | null {
  const t = (text ?? "").replace(/[*`#>]/g, "").trim();
  if (!t) return null;
  const one = /^(.+?[.!?])(\s|$)/.exec(t.split("\n")[0])?.[1] ?? t.split("\n")[0];
  return one.length > 140 ? `${one.slice(0, 137).trimEnd()}…` : one;
}

/** A run's headline: what went wrong when it failed, else the first sentence of what it did. */
function runHeadline(turn: Turn): string {
  if (turn.outcome.tone === "danger" && turn.run.error)
    return firstSentence(turn.run.error) ?? turn.outcome.text;
  return firstSentence(turn.summary) ?? turn.outcome.text;
}

export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

const mrName = (mr: Mr) => `${mr.kind.toUpperCase()} #${mr.number}`;

function runSteps(turns: Turn[]): Step[] {
  return turns.map((turn) => ({
    kind: "run",
    key: turn.run.id,
    title: turn.title,
    headline: runHeadline(turn),
    tone: turn.outcome.tone,
    at: turn.run.created_at,
    turn,
  }));
}

const refused = (log: MrLogEntry[]) =>
  log.some((e) => e.text.startsWith("The host refused auto-merge")) &&
  !log.some((e) => /^Auto-merge (turned on|is on)/.test(e.text));

/** The engine's own moves back to review (a green pipeline with nothing to fix, an answer or approval ask
 * on the MR) push nothing; their reason says what happened, without the leading `MR !n: `. */
const BACK_TO_REVIEW = /:\s*back to review$/;
const noPushHeadline = (reason: string) =>
  reason
    .replace(/^MR !\d+:\s*/, "")
    .replace(BACK_TO_REVIEW, "")
    .replace(/^./, (c) => c.toUpperCase());

/** One step per move into review: the first "Opened", a later one a fix pushed, or, for the engine's own
 * moves back to review, what it found (nothing pushed). An MR with no such move (shipped before moves were
 * kept) is one step at the end. */
function pushSteps(detail: TicketDetail, mr: Mr): Step[] {
  const moves = [...detail.moves].reverse().filter((m) => m.to_status === "review");
  const entries = moves.length
    ? moves.map((m) => ({ at: m.at, reason: m.reason }))
    : [{ at: null, reason: "" }];
  return entries.map(({ at, reason }, i) => {
    const pushed = i === 0 || !BACK_TO_REVIEW.test(reason);
    return {
      kind: "mr",
      key: `mr-${i}`,
      title:
        i === 0
          ? `${mr.kind.toUpperCase()} opened`
          : pushed
            ? `${mr.kind.toUpperCase()} updated`
            : "Back to review",
      headline:
        i === 0
          ? `Opened ${mrName(mr)}`
          : pushed
            ? `Pushed the fix to ${mrName(mr)}`
            : noPushHeadline(reason),
      tone: "info",
      at,
      mr,
      log: [],
      latest: i === entries.length - 1,
    };
  });
}

/** Each merge-log line goes to the push or feedback step before it (up to the next one); their headlines
 * then say what those lines did. The latest push of an open MR with nothing said ends with where it
 * stands. */
function attachLog(list: Step[], log: MrLogEntry[], mr: Mr): Step[] {
  const holders = list
    .filter((s): s is Extract<Step, { kind: "mr" | "feedback" }> => s.kind === "mr" || s.kind === "feedback")
    .filter((s) => s.at !== null);
  const loose = list.find((s) => s.kind === "mr" && s.at === null) as
    Extract<Step, { kind: "mr" }> | undefined;
  for (const e of log) {
    if (e.text === "Approved" || e.text === "Approval withdrawn" || e.text === "Merged") continue;
    const at = e.kind === "check" ? e.last_at : e.at; // a folded check belongs with its latest check
    const owner = [...holders].reverse().find((s) => s.at! <= at) ?? loose ?? holders[0];
    owner?.log.push(e);
  }
  return list.map((s) => {
    if (s.kind !== "mr" && s.kind !== "feedback") return s;
    const said = phrases(s.log);
    let headline = [s.headline, ...said].join(" · ");
    if (s.kind === "mr" && s.latest && mr.state === "open" && !said.length)
      headline += mr.approved ? " · approved" : " · waiting for approval";
    const tone = s.kind === "mr" && refused(s.log) ? "warning" : s.tone;
    return { ...s, headline, tone };
  });
}

function mergedStep(detail: TicketDetail, mr: Mr): Step {
  const line = detail.merge_log.find((e) => e.text === "Merged");
  const done = detail.moves.find((m) => m.to_status === "done");
  const by = mr.auto_merge === "on" ? " by auto-merge" : "";
  return {
    kind: "merged",
    key: "merged",
    title: "Merged",
    headline: `${mrName(mr)} merged${by}`,
    tone: "success",
    at: line?.at ?? done?.at ?? null,
    mr,
  };
}

function closedStep(detail: TicketDetail): Step {
  const { status, issue } = detail.ticket;
  const abandoned = status === "abandoned";
  const what = abandoned ? "Ticket abandoned" : "Ticket done";
  return {
    kind: "closed",
    key: "closed",
    title: "Closed",
    headline: issue && !abandoned ? `${what} · issue #${issue.number} closed` : what,
    tone: abandoned ? "neutral" : "success",
    at: detail.moves.find((m) => m.to_status === status)?.at ?? null,
  };
}

/** Merged, when its MR was; Closed, once the ticket is done or abandoned. */
function endSteps(detail: TicketDetail, mr: Mr | null | undefined): Step[] {
  const out: Step[] = [];
  if (mr?.state === "merged") out.push(mergedStep(detail, mr));
  if (["done", "abandoned"].includes(detail.ticket.status)) out.push(closedStep(detail));
  return out;
}

/** Steps go by time (equal times keep their order: Merged before Closed); a step without a time (an old MR
 * without moves) goes last. */
function byTime(list: Step[]): Step[] {
  const timed = list.filter((s) => s.at !== null).sort((a, b) => a.at!.localeCompare(b.at!));
  return [...timed, ...list.filter((s) => s.at === null)];
}

/** When it was ticketed: the spec run that wrote it, else its first run or move. */
function ticketedAt(detail: TicketDetail, turns: Turn[]): string | null {
  const first = [...turns.map((t) => t.run.created_at), ...detail.moves.map((m) => m.at)].sort()[0];
  return detail.ticketed_at ?? first ?? null;
}

/** The ticket's steps in order of time: Ticketed, its runs, each push to its MR, each piece of feedback,
 * the merge and the close. */
export function steps(detail: TicketDetail, turns: Turn[]): Step[] {
  const { ticket } = detail;
  const mr = ticket.mr;
  const ticketed: Step = {
    kind: "ticketed",
    key: "ticketed",
    title: "Ticketed",
    headline: `Made from ${ticket.requirement}: ${plural(ticket.scenarios.length, "scenario")}`,
    tone: "neutral",
    at: ticketedAt(detail, turns),
  };
  const log = [...detail.merge_log].reverse();
  const moved = feedbackSteps(detail.moves.slice().reverse(), turns);
  const feedback = [...moved, ...typedFeedback(turns, moved), ...approvalSteps(log)];
  let middle: Step[] = byTime([...runSteps(turns), ...(mr ? pushSteps(detail, mr) : []), ...feedback]);
  if (mr) middle = attachLog(middle, log, mr);
  return [ticketed, ...middle, ...endSteps(detail, mr)];
}
