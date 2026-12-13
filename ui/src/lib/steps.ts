import type { TicketDetail } from "@/api/types";
import type { Tone } from "@/lib/status";
import { reviewRound, type Turn } from "@/lib/turns";

type Mr = NonNullable<TicketDetail["ticket"]["mr"]>;

/** One step of the ticket's story, oldest first: it was ticketed, then each run (a turn), a review round's
 * comments before the pass that fixed them, and its MR at the end. */
export type Step =
  | { kind: "ticketed"; key: string; title: string; headline: string; tone: Tone }
  | { kind: "run"; key: string; title: string; headline: string; tone: Tone; turn: Turn }
  | {
      kind: "review";
      key: string;
      title: string;
      headline: string;
      tone: Tone;
      round: string;
      comments: string | null;
      at: string;
    }
  | { kind: "mr"; key: string; title: string; headline: string; tone: Tone; mr: Mr };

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

function mrHeadline(mr: Mr): { title: string; headline: string; tone: Tone } {
  const what = mr.kind.toUpperCase();
  if (mr.state === "merged")
    return { title: "Merged", headline: `${what} #${mr.number} merged`, tone: "success" };
  if (mr.state === "closed")
    return { title: `${what} closed`, headline: `${what} #${mr.number} closed`, tone: "neutral" };
  const parts = [`${what} #${mr.number} open`, mr.approved ? "approved" : "waiting for approval"];
  if (mr.auto_merge === "refused") parts.push("auto-merge refused");
  else if (mr.auto_merge === "on") parts.push("merges itself once green");
  return {
    title: `${what} #${mr.number}`,
    headline: parts.join(" · "),
    tone: mr.auto_merge === "refused" ? "warning" : "info",
  };
}

function reviewStep(turn: Turn, round: string): Step {
  const comments = turn.run.note ?? null;
  const count = comments ? comments.split(/\n\s*\n|\n(?=\d+\.|- )/).filter((c) => c.trim()).length : 0;
  return {
    kind: "review",
    key: `review-${round}`,
    title: `Review ${round}`,
    headline: count
      ? `The reviewers asked for ${count} change${count === 1 ? "" : "s"}`
      : "The reviewers asked for changes",
    tone: "info",
    round,
    comments,
    at: turn.run.created_at,
  };
}

/** The ticket's steps: Ticketed, its turns (each review round's comments as a step before the first pass that
 * fixed them), then its MR/PR. */
export function steps(detail: TicketDetail, turns: Turn[]): Step[] {
  const { ticket } = detail;
  const out: Step[] = [
    {
      kind: "ticketed",
      key: "ticketed",
      title: "Ticketed",
      headline: `Made from ${ticket.requirement}: ${ticket.scenarios.length} scenario${ticket.scenarios.length === 1 ? "" : "s"}`,
      tone: "neutral",
    },
  ];
  const rounds = new Set<string>();
  for (const turn of turns) {
    const round = reviewRound(turn.run);
    if (round && !rounds.has(round)) {
      rounds.add(round);
      out.push(reviewStep(turn, round));
    }
    out.push({
      kind: "run",
      key: turn.run.id,
      title: turn.title,
      headline: runHeadline(turn),
      tone: turn.outcome.tone,
      turn,
    });
  }
  if (ticket.mr) out.push({ kind: "mr", key: "mr", ...mrHeadline(ticket.mr), mr: ticket.mr });
  return out;
}
