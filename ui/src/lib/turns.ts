import type { ResolverAudit, Run, TicketMove } from "@/api/types";
import { totalTokens } from "@/lib/format";
import type { Tone } from "@/lib/status";

/** One turn of the ticket's loop: a run, with why it ran, what came of it and what it cost, in plain words. */
export type Turn = {
  n: number; // 1 = the ticket's first run
  run: Run;
  title: string; // "Plan 1", "Build 2" (a review fix pass too), "Resolver"
  why: string;
  quote: string | null; // the words behind the why: a human reply, a replan fix, review comments
  outcome: { tone: Tone; text: string };
  change: { from: string; to: string } | null; // the status move it made
  summary: string | null; // what it did, in one short paragraph
  seconds: number | null;
  cost: number;
  tokens: number;
  audit: ResolverAudit | null;
};

const AGENT: Record<string, string> = {
  plan: "Plan",
  build: "Build",
  verify: "Verify",
  close: "Close",
  resolver: "Resolver",
  qa: "QA",
  docs: "Docs",
};

const BECAUSE: Record<string, string> = {
  plan: "The ticket was picked up from To do",
  build: "The plan was ready",
  verify: "The build was done",
  close: "Verification passed",
  qa: "The build was done: the change is used before its MR",
  docs: "QA was done: the user guide may need the change",
};

const STAGE_ORDER = ["todo", "planned", "built", "verified", "qa", "docs", "review", "done"];

type Action = {
  type?: string;
  stage?: string;
  fix?: string;
  answer?: string;
  question?: string;
  ask?: string;
  summary?: string;
  note?: string;
  body?: string;
  model?: string;
};

function parseAction(text: string | null | undefined): Action | null {
  if (!text) return null;
  try {
    const v: unknown = JSON.parse(text);
    return v && typeof v === "object" ? (v as Action) : null;
  } catch {
    return null;
  }
}

/** The resolver's action JSON at the end of its output, when the audit has none. */
function actionOf(run: Run, audit: ResolverAudit | null): Action | null {
  const fromAudit = parseAction(audit?.action);
  if (fromAudit) return fromAudit;
  const blocks = [...(run.output ?? "").matchAll(/```json\s*([\s\S]*?)```/g)];
  return parseAction(blocks.at(-1)?.[1]);
}

export const reviewRound = (run: Run) => /^review=(\d+)/.exec(run.args ?? "")?.[1] ?? null;

/** The first real paragraph of a run's report: no headings, no code, at most ~320 characters. */
export function lead(output: string | null | undefined): string | null {
  if (!output) return null;
  const text = output.replace(/```[\s\S]*?```/g, "");
  for (const para of text.split(/\n\s*\n/)) {
    const p = para.trim();
    if (!p || /^#/.test(p) || /^\*\*[^*]+:?\*\*:?$/.test(p) || /^[-*] /.test(p)) continue;
    return p.length > 320 ? `${p.slice(0, 317).trimEnd()}…` : p;
  }
  return null;
}

/** Where a run left the ticket: its end status, else the latest move it made. */
function endOf(run: Run, moves: TicketMove[]): string | null {
  if (run.end_status) return run.end_status;
  return moves.find((m) => m.run_id === run.id)?.to_status ?? null;
}

const backwards = (from: string, to: string) => {
  const a = STAGE_ORDER.indexOf(from);
  const b = STAGE_ORDER.indexOf(to);
  return a >= 0 && b >= 0 && b < a;
};

const ASKED = new Set(["escalated", "sent_to_you", "suggested"]);

function actionText(a: Action): string {
  const texts: Record<string, string> = {
    retry: `Retried ${a.stage ?? "the stage"}`,
    replan: "Asked for a new plan",
    answer: `Answered ${a.question ?? "the question"}`,
    "edit-ticket": "Edited the ticket",
    retitle: "Retitled the ticket",
    rebuild: "Rebuilt",
    fix: "Fixed it",
    reply: "Answered on the MR",
    "rerun-ci": "Ran the failed jobs again",
    fallback: "Let the fix pass run",
  };
  const type = a.type ?? "";
  const text = texts[type] ?? `Chose “${type.replace(/-/g, " ")}”`;
  return a.model ? `${text} on ${modelName(a.model)}` : text;
}

/** "claude-opus-5-5" → "Opus 5.5". */
export function modelName(id: string): string {
  const m = /^claude-([a-z]+)-(\d+)(?:-(\d))?\b/.exec(id);
  if (!m) return id;
  const family = m[1]!.charAt(0).toUpperCase() + m[1]!.slice(1);
  return m[3] ? `${family} ${m[2]}.${m[3]}` : `${family} ${m[2]}`;
}

/** The triage judge's run: it read new MR feedback before any fix pass (the resolver follows when it is
 * unsure). */
export const isTriage = (run: Run) => run.agent === "triage";

/** A run that decides what happens to the ticket (the resolver, the triage judge) rather than working on it. */
export const decides = (run: Run) => run.agent === "resolver" || run.agent === "triage";

function resolverOutcome(run: Run, audit: ResolverAudit | null): Turn["outcome"] {
  const a = actionOf(run, audit);
  const o = audit?.outcome ?? "";
  if (o === "failed") return { tone: "danger", text: "Could not act" };
  if (ASKED.has(o) || a?.type === "escalate") return { tone: "warning", text: "Asked you" };
  return a?.type ? { tone: "success", text: actionText(a) } : { tone: "neutral", text: "Done" };
}

const RUN_STATE: Partial<Record<string, Turn["outcome"]>> = {
  queued: { tone: "progress", text: "Waiting for a slot" },
  running: { tone: "progress", text: "Running" },
  failed: { tone: "danger", text: "Failed" },
  interrupted: { tone: "warning", text: "Interrupted" },
};

const MOVED_TO: Partial<Record<string, Turn["outcome"]>> = {
  blocked: { tone: "warning", text: "Blocked" },
  awaiting_approval: { tone: "info", text: "Waiting for your approval" },
};

function moveOutcome(change: { from: string; to: string }): Turn["outcome"] {
  const known = MOVED_TO[change.to];
  if (known) return known;
  if (backwards(change.from, change.to)) return { tone: "warning", text: "Sent back" };
  return { tone: "success", text: "Moved on" };
}

function outcomeOf(
  run: Run,
  change: Turn["change"],
  end: string | null,
  audit: ResolverAudit | null,
): Turn["outcome"] {
  const state = RUN_STATE[run.status];
  if (state) return state;
  if (decides(run)) return resolverOutcome(run, audit);
  if (change) return moveOutcome(change);
  if (end !== null) return { tone: "warning", text: "Stopped without moving on" };
  return { tone: "success", text: "Finished" };
}

type Why = { why: string; quote: string | null };

const AFTER: Record<string, (a: Action, run: Run) => Why> = {
  replan: (a, run) => ({ why: "The resolver asked for a new plan", quote: a.fix ?? run.note ?? null }),
  answer: (a) => ({
    why: `The resolver answered ${a.question ?? "the open question"}`,
    quote: a.answer ?? null,
  }),
};

/** Why a run ran right after the resolver: the action it took, and whether a human reply sent it. */
function afterResolver(resolver: Turn, run: Run): Why | null {
  const a = actionOf(resolver.run, resolver.audit);
  if (!a?.type) return null;
  const audit = resolver.audit;
  const base = AFTER[a.type]?.(a, run) ?? {
    why: `The resolver: ${actionText(a).toLowerCase()}`,
    quote: audit?.reply ?? null,
  };
  return audit?.sent_by === "human" ? { ...base, why: `${base.why} after your reply` } : base;
}

function special(run: Run): Why | null {
  const round = reviewRound(run);
  if (round) return { why: `Fix the comments from review round ${round}`, quote: run.note ?? null };
  const tried = /^qa=(\d+)/.exec(run.args ?? "")?.[1];
  if (tried) return { why: `Fix what came out of QA ${tried}`, quote: run.note ?? null };
  if (run.args === "batch") return { why: "Planned in one batch with other tickets", quote: null };
  return null;
}

/** Why a stage run ran: review comments, a resolver action just before it, a note, a retry, or the next stage. */
function whyOf(run: Run, before: Turn[]): Why {
  const last = before.at(-1);
  const viaResolver = last && decides(last.run) ? afterResolver(last, run) : null;
  const first = special(run) ?? viaResolver;
  if (first) return first;
  if (run.note) return { why: "Asked to run again with a note", quote: run.note };
  return retryOf(run, before) ?? { why: BECAUSE[run.agent] ?? "Next stage", quote: null };
}

/** A run after its own stage's last run ended badly is another try. */
function retryOf(run: Run, before: Turn[]): Why | null {
  const prev = [...before].reverse().find((t) => t.run.agent === run.agent);
  if (!prev || (prev.outcome.tone !== "danger" && prev.outcome.tone !== "warning")) return null;
  return { why: `Another try: ${prev.title} ended “${prev.outcome.text.toLowerCase()}”`, quote: null };
}

function seconds(run: Run): number | null {
  if (!run.finished_at) return null;
  return Math.max(0, Math.round((Date.parse(run.finished_at) - Date.parse(run.created_at)) / 1000));
}

/** "Plan 1", "Build 2" (a review fix pass is a build too, counted with them); the resolver and the triage judge
 * unnumbered (their detail says why they ran). */
function titleOf(run: Run, counts: Map<string, number>): string {
  const k = (counts.get(run.agent) ?? 0) + 1;
  counts.set(run.agent, k);
  if (isTriage(run)) return "Triage";
  if (run.agent === "resolver") return "Resolver";
  return `${AGENT[run.agent] ?? run.agent} ${k}`;
}

function summaryOf(run: Run, audit: ResolverAudit | null): string | null {
  if (!decides(run)) return lead(run.output);
  const a = actionOf(run, audit);
  const said = a ? [a.summary, a.ask, a.fix, a.answer, a.body, a.note].find(Boolean) : undefined;
  return said ?? audit?.reasoning ?? lead(run.output);
}

function resolverWhy(audit: ResolverAudit | null): Why {
  return { why: audit?.why ?? "The ticket needed a look", quote: audit?.reply ?? null };
}

function turnOf(run: Run, n: number, before: Turn[], ctx: Ctx): Turn {
  const audit = ctx.audits.get(run.id) ?? null;
  const resolver = decides(run);
  const end = resolver ? null : endOf(run, ctx.moves);
  const from = run.ticket_status ?? null;
  const change = from && end && end !== from ? { from, to: end } : null;
  const reason = resolver ? resolverWhy(audit) : whyOf(run, before);
  return {
    n,
    run,
    title: titleOf(run, ctx.counts),
    ...reason,
    outcome: outcomeOf(run, change, end, audit),
    change,
    summary: summaryOf(run, audit),
    seconds: seconds(run),
    cost: Number(run.cost ?? 0),
    tokens: totalTokens(run),
    audit,
  };
}

type Ctx = { audits: Map<string, ResolverAudit>; moves: TicketMove[]; counts: Map<string, number> };

/** The ticket's runs as turns, oldest first. `runs` and `moves` come newest first (as the API sends them). */
export function turns(runs: Run[], moves: TicketMove[], audits: ResolverAudit[]): Turn[] {
  const byRun = new Map<string, ResolverAudit>();
  for (const a of audits) if (a.resolver_run) byRun.set(a.resolver_run.id, a);
  const ctx: Ctx = { audits: byRun, moves, counts: new Map() };
  const out: Turn[] = [];
  [...runs].reverse().forEach((run, i) => out.push(turnOf(run, i + 1, out, ctx)));
  return out;
}
