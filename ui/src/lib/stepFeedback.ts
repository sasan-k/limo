import type { MrLogEntry, TicketMove } from "@/api/types";
import type { Tone } from "@/lib/status";
import { firstSentence, plural, type FeedbackSort, type Step } from "@/lib/steps";
import { reviewRound, type Turn } from "@/lib/turns";

const countComments = (text: string) => text.split(/\n\s*\n|\n(?=\d+\.|- )/).filter((c) => c.trim()).length;

/** The comments a review fix pass got: the first fix run that started after the feedback came in. */
function commentsAfter(at: string, turns: Turn[]): string | null {
  const fix = turns.find((t) => reviewRound(t.run) && t.run.created_at >= at);
  return fix?.run.note ?? null;
}

type Read = { sort: FeedbackSort; headline: string; tone: Tone };

/** A red pipeline and conflicts with the default branch a check sent to Build, or null. */
function problems(reason: string): Read | null {
  const failed = /pipeline failed/.test(reason);
  const base = /conflicts with (\S+)/.exec(reason)?.[1];
  if (!failed && !base) return null;
  const parts = [
    failed && "The pipeline failed",
    base && `${failed ? "conflicts" : "Conflicts"} with ${base}`,
  ];
  const said = parts.filter(Boolean).join(" and ");
  return { sort: failed ? "ci" : "conflict", headline: `${said}: Build fixes it`, tone: "danger" };
}

/** What a move out of review says came back: comments (from whom), a red pipeline, conflicts. */
function readMove(move: TicketMove, comments: string | null): Read {
  const reason = move.reason;
  const said = /New (?:review )?comments on (?:MR|PR) \S+?(?: from (.+?))?(?::|$)/.exec(reason);
  if (said) {
    const n = comments ? countComments(comments) : 0;
    const asked = n ? `asked for ${plural(n, "change")}` : "asked for changes";
    return {
      sort: "comments",
      headline: `${said[1] ?? "The reviewers"} ${asked}: Build fixes them`,
      tone: "info",
    };
  }
  return (
    problems(reason) ?? {
      sort: "other",
      headline: firstSentence(reason) ?? "Sent back from review",
      tone: "warning",
    }
  );
}

const FEEDBACK_TITLE: Record<FeedbackSort, string> = {
  comments: "Review",
  ci: "Build failed",
  conflict: "Conflicts",
  approved: "Approved",
  withdrawn: "Approval withdrawn",
  other: "Sent back",
};

/** Every move out of review but the merge: what came back from the MR and sent the ticket on. */
export function feedbackSteps(moves: TicketMove[], turns: Turn[]): Step[] {
  return moves
    .filter((m) => m.from_status === "review" && m.to_status !== "done")
    .map((m, i) => {
      const comments = commentsAfter(m.at, turns);
      const read = readMove(m, comments);
      const title = FEEDBACK_TITLE[read.sort];
      return {
        kind: "feedback",
        key: `feedback-${i}`,
        title,
        ...read,
        at: m.at,
        sort: read.sort,
        comments: read.sort === "comments" ? comments : null,
        log: [],
      };
    });
}

/** A review fix pass with no move out of review before it (comments typed in Limo): its feedback, when the
 * comments came in. */
export function typedFeedback(turns: Turn[], found: Step[]): Step[] {
  const out: Step[] = [];
  const rounds = new Set<string>();
  turns.forEach((turn, i) => {
    const round = reviewRound(turn.run);
    if (!round || rounds.has(round)) return;
    rounds.add(round);
    const since = turns[i - 1]?.run.created_at ?? "";
    const at = turn.run.created_at;
    if (found.some((s) => s.at !== null && s.at > since && s.at <= at)) return;
    const comments = turn.run.note ?? null;
    const n = comments ? countComments(comments) : 0;
    out.push({
      kind: "feedback",
      key: `typed-${round}`,
      title: "Review",
      headline: n ? `Review asked for ${plural(n, "change")}: Build fixes them` : "Review asked for changes",
      tone: "info",
      at,
      sort: "comments",
      comments,
      log: [],
    });
  });
  return out;
}

/** An approval (or its withdrawal) the MR checks saw. */
export function approvalSteps(log: MrLogEntry[]): Step[] {
  return log
    .filter((e) => e.text === "Approved" || e.text === "Approval withdrawn")
    .map((e, i) => {
      const approved = e.text === "Approved";
      return {
        kind: "feedback",
        key: `approval-${i}`,
        title: approved ? "Approved" : "Approval withdrawn",
        headline: approved ? "The reviewers approved" : "The approval was withdrawn",
        tone: approved ? "success" : "warning",
        at: e.at,
        sort: approved ? "approved" : "withdrawn",
        comments: null,
        log: [],
      };
    });
}

/** The merge-log lines worth a word in a step's headline, in the words a person uses. */
const PHRASES: [RegExp, (m: RegExpExecArray) => string][] = [
  [/^Asked .*to review|^Asked for a review|^Asked to review the fix again/, () => "asked for review"],
  [/^Asked to approve again/, () => "asked to approve again"],
  [/^Asked to check the answers|^Answers of round/, () => "answered the questions"],
  [/^Merged the latest (\S+)/, (m) => `caught up with ${m[1]}`],
  [/^Reviewers are asked once the pipeline passes/, () => "waits for the pipeline"],
  [/^Pushed the commits a fix pass left/, () => "pushed what a fix pass left"],
  [/^Auto-merge turned on/, () => "auto-merge set"],
  [/^Auto-merge is on/, () => "auto-merge on, merges once green"],
  [/^Ready to merge already/, () => "merged right away"],
  [/^The host refused auto-merge/, () => "auto-merge refused"],
  [/^Auto-merge is asked for again once/, () => "auto-merge again once green"],
  [/^Auto-merge waits until/, () => "auto-merge waits for dependencies"],
  [/^Auto-merge is off/, () => "auto-merge off: a person merges"],
  [/^Ignored a status reply/, () => "ignored a status reply"],
  [/review rounds: a person decides/, () => "round limit: you decide"],
];

export function phrases(log: MrLogEntry[]): string[] {
  const out: string[] = [];
  for (const e of log) {
    for (const [re, say] of PHRASES) {
      const m = re.exec(e.text);
      if (m) {
        const p = say(m);
        if (!out.includes(p)) out.push(p);
        break;
      }
    }
  }
  return out;
}
