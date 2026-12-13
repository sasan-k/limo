import type { MrLogEntry, TicketDetail, TicketMove } from "@/api/types";
import type { Tone } from "@/lib/status";
import { reviewRound, type Turn } from "@/lib/turns";

type Mr = NonNullable<TicketDetail["ticket"]["mr"]>;

type Base = { key: string; title: string; headline: string; tone: Tone; at: string | null };

/** One step of the ticket's story, in order of time: it was ticketed, then each run (a turn), each push to
 * its MR/PR (opened, then updated), each review round's comments, and the merge. */
export type Step =
  | (Base & { kind: "ticketed" })
  | (Base & { kind: "run"; turn: Turn })
  | (Base & { kind: "review"; round: string; comments: string | null })
  | (Base & { kind: "mr"; mr: Mr; log: MrLogEntry[]; latest: boolean });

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

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function reviewStep(turn: Turn, round: string, moves: TicketMove[]): Step {
  const comments = turn.run.note ?? null;
  const count = comments ? comments.split(/\n\s*\n|\n(?=\d+\.|- )/).filter((c) => c.trim()).length : 0;
  const left = moves.filter((m) => m.from_status === "review" && m.at <= turn.run.created_at).at(-1);
  return {
    kind: "review",
    key: `review-${round}`,
    title: `Review ${round}`,
    headline: count
      ? `The reviewers asked for ${plural(count, "change")}`
      : "The reviewers asked for changes",
    tone: "info",
    at: left?.at ?? turn.run.created_at,
    round,
    comments,
  };
}

function runSteps(turns: Turn[], moves: TicketMove[]): Step[] {
  const out: Step[] = [];
  const rounds = new Set<string>();
  for (const turn of turns) {
    const round = reviewRound(turn.run);
    if (round && !rounds.has(round)) {
      rounds.add(round);
      out.push(reviewStep(turn, round, moves));
    }
    const { run } = turn;
    out.push({
      kind: "run",
      key: run.id,
      title: turn.title,
      headline: runHeadline(turn),
      tone: turn.outcome.tone,
      at: run.created_at,
      turn,
    });
  }
  return out;
}

/** Where the MR stands now: approved or not, and auto-merge. */
function standing(mr: Mr): string {
  const parts = [mr.approved ? "approved" : "waiting for approval"];
  if (mr.auto_merge === "refused") parts.push("auto-merge refused");
  else if (mr.auto_merge === "on") parts.push("merges itself once green");
  return parts.join(" · ");
}

function mergedStep(detail: TicketDetail, mr: Mr): Step {
  const what = mr.kind.toUpperCase();
  return {
    kind: "mr",
    key: "merged",
    title: "Merged",
    headline: `${what} #${mr.number} merged`,
    tone: "success",
    at: detail.moves.find((m) => m.to_status === "done")?.at ?? null,
    mr,
    log: [],
    latest: false,
  };
}

/** One step per push to the MR (each move into review: Build finished and pushed), the first "Opened", the
 * rest "Updated"; each holds the merge-log lines up to the next push. An MR with no such move (shipped
 * before moves were kept) is one step at the end. A merged MR ends with Merged. */
function mrSteps(detail: TicketDetail): Step[] {
  const mr = detail.ticket.mr;
  if (!mr) return [];
  const what = mr.kind.toUpperCase();
  const pushes = [...detail.moves]
    .reverse()
    .filter((m) => m.to_status === "review")
    .map((m) => m.at);
  const times = pushes.length ? pushes : [null];
  const log = [...detail.merge_log].reverse();
  const out: Step[] = times.map((at, i) => {
    const next = times[i + 1] ?? null;
    const latest = i === times.length - 1;
    const verb = i === 0 ? "Opened" : "Updated";
    return {
      kind: "mr",
      key: `mr-${i}`,
      title: what,
      headline: `${verb} ${what} #${mr.number}${latest && mr.state === "open" ? ` · ${standing(mr)}` : ""}`,
      tone: latest && mr.auto_merge === "refused" ? "warning" : "info",
      at,
      mr,
      log: log.filter((e) => (at === null || e.at >= at) && (next === null || e.at < next)),
      latest,
    };
  });
  if (mr.state === "merged") out.push(mergedStep(detail, mr));
  return out;
}

/** Steps without a time (ticketed first; an old MR without moves last) keep their place; the rest go by
 * time. */
function byTime(list: Step[]): Step[] {
  const timed = list.filter((s) => s.at !== null).sort((a, b) => a.at!.localeCompare(b.at!));
  return [
    ...list.filter((s) => s.kind === "ticketed"),
    ...timed,
    ...list.filter((s) => s.at === null && s.kind !== "ticketed"),
  ];
}

/** The ticket's steps in order of time: Ticketed, its runs, each review round, each push to its MR. */
export function steps(detail: TicketDetail, turns: Turn[]): Step[] {
  const { ticket } = detail;
  const ticketed: Step = {
    kind: "ticketed",
    key: "ticketed",
    title: "Ticketed",
    headline: `Made from ${ticket.requirement}: ${plural(ticket.scenarios.length, "scenario")}`,
    tone: "neutral",
    at: null,
  };
  return byTime([ticketed, ...runSteps(turns, detail.moves), ...mrSteps(detail)]);
}
