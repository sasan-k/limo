import type { BoardTicket } from "@/api/types";
import { statusLook } from "@/lib/status";

/** A board column: the stage a ticket is in now, or waits for next. Stored statuses name the last finished
 * stage (planned = plan done), so a `planned` ticket sits in Building until build finishes and moves it on. */
export type Stage = { id: string; label: string; status: string };

/** Stage per stored ticket status; `todo` is planning when queued (or its plan is running). */
const NEXT_STAGE: Record<string, string> = {
  planned: "building",
  built: "verifying",
  verified: "closing",
  qa: "qa",
  docs: "qa",
  review: "review",
};

export const STAGES: Stage[] = [
  { id: "todo", label: "todo", status: "todo" },
  { id: "planning", label: "planning", status: "planned" },
  { id: "building", label: "building", status: "built" },
  { id: "verifying", label: "verifying", status: "verified" },
  { id: "closing", label: "closing", status: "verified" },
  { id: "qa", label: "QA & docs", status: "qa" },
  { id: "review", label: "in review", status: "review" },
  { id: "done", label: "done", status: "done" },
  { id: "blocked", label: "blocked", status: "blocked" },
  { id: "abandoned", label: "abandoned", status: "abandoned" },
];

const KNOWN = new Set(["todo", ...Object.keys(NEXT_STAGE), ...STAGES.map((s) => s.id)]);

/** The stage column a ticket shows in; any other status (e.g. awaiting_approval) is its own column. A planned
 * ticket whose build has not started (`working` false, no build tried) stays in planning until a run slot frees. */
export function stageOf(ticket: BoardTicket, planning: boolean, working = false): string {
  if (ticket.status === "todo") return planning ? "planning" : "todo";
  if (ticket.status === "planned" && ticket.build_tries === 0 && !working) return "planning";
  return NEXT_STAGE[ticket.status] ?? ticket.status;
}

/** Board columns: the fixed stages, with any status the board reports that maps to none added before done. */
export function boardStages(statuses: string[]): Stage[] {
  const extra = statuses
    .filter((s) => !KNOWN.has(s))
    .map((s) => ({ id: s, label: s.replace(/_/g, " "), status: s }));
  const done = STAGES.findIndex((s) => s.id === "done");
  return [...STAGES.slice(0, done), ...extra, ...STAGES.slice(done)];
}

/** Header tone and icon of a stage column. */
export function stageLook(stage: Stage) {
  return statusLook("ticket", stage.status);
}
