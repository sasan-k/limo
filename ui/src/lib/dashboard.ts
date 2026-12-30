import { Circle, CircleCheck, GitPullRequest, Hammer, OctagonAlert, type LucideIcon } from "lucide-react";

import type { BoardTicket, RequirementCost } from "@/api/types";
import type { Tone } from "@/lib/status";

/** A stage groups ticket statuses for the Home page: what is waiting, moving, in review, done or stuck. */
export type Stage = { key: string; label: string; tone: Tone; icon: LucideIcon; statuses: string[] };

export const STAGES: Stage[] = [
  { key: "todo", label: "To do", tone: "neutral", icon: Circle, statuses: ["todo"] },
  {
    key: "progress",
    label: "In progress",
    tone: "progress",
    icon: Hammer,
    statuses: ["planned", "built", "verified", "qa", "docs", "awaiting_approval"],
  },
  { key: "review", label: "In review", tone: "info", icon: GitPullRequest, statuses: ["review"] },
  { key: "done", label: "Done", tone: "success", icon: CircleCheck, statuses: ["done"] },
  { key: "blocked", label: "Blocked", tone: "danger", icon: OctagonAlert, statuses: ["blocked"] },
];

export type StageCount = Stage & { count: number };

/** How many tickets sit in each stage (abandoned tickets are in none). */
export function stageCounts(tickets: BoardTicket[]): StageCount[] {
  return STAGES.map((stage) => ({
    ...stage,
    count: tickets.filter((t) => stage.statuses.includes(t.status)).length,
  }));
}

/** Tickets still meant to ship: every ticket but the abandoned ones. */
export function liveTickets(tickets: BoardTicket[]): BoardTicket[] {
  return tickets.filter((t) => t.status !== "abandoned");
}

export type RequirementProgress = RequirementCost & { done: number; total: number };

/** Each requirement document with how many of its (not abandoned) tickets are done. */
export function requirementProgress(rows: RequirementCost[], tickets: BoardTicket[]): RequirementProgress[] {
  const live = liveTickets(tickets);
  return rows.map((row) => {
    const own = live.filter((t) => t.requirement === row.requirement);
    return { ...row, done: own.filter((t) => t.status === "done").length, total: own.length };
  });
}

/** Whole percent of `part` in `whole`; 0 when there is nothing. */
export function percent(part: number, whole: number): number {
  return whole === 0 ? 0 : Math.round((part / whole) * 100);
}
