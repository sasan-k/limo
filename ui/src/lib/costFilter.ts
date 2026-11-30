import type { CostTotals } from "@/api/types";

export const ALL = "all";

export type CostFilter = { requirement: string; agent: string };

export type FilteredCosts = {
  perAgent: Array<[string, string]>;
  perTicket: Array<[string, string]>;
  perAgentTicket: Array<[string, string]>;
  overall: string;
};

/** "1.500000" → 1500000 (API money is a 6-place decimal string; integers avoid float drift). */
function micros(amount: string): number {
  const [whole = "0", frac = ""] = amount.split(".");
  return Number(whole) * 1_000_000 + Number(frac.padEnd(6, "0").slice(0, 6));
}

function usd(m: number): string {
  return `${Math.floor(m / 1_000_000)}.${String(m % 1_000_000).padStart(6, "0")}`;
}

/** Runs outside any ticket (spec, architecture) are grouped under the engine's "none". */
function ticketLabel(ticket: string): string {
  return ticket === "none" ? "no ticket" : ticket;
}

function add(into: Map<string, number>, key: string, m: number): void {
  into.set(key, (into.get(key) ?? 0) + m);
}

/** The project's totals narrowed to one requirement document and/or one agent, rebuilt from the
 * agent-on-ticket rows (each names its requirement). `ALL` keeps every row. */
export function filterCosts(costs: CostTotals, filter: CostFilter): FilteredCosts {
  const rows = costs.per_agent_ticket.filter(
    (r) =>
      (filter.requirement === ALL || r.requirement === filter.requirement) &&
      (filter.agent === ALL || r.agent === filter.agent),
  );
  const perAgent = new Map<string, number>();
  const perTicket = new Map<string, number>();
  let overall = 0;
  for (const r of rows) {
    const m = micros(r.cost);
    add(perAgent, r.agent, m);
    add(perTicket, ticketLabel(r.ticket), m);
    overall += m;
  }
  const entries = (map: Map<string, number>) => [...map].map(([k, m]): [string, string] => [k, usd(m)]);
  return {
    perAgent: entries(perAgent),
    perTicket: entries(perTicket),
    perAgentTicket: rows.map((r): [string, string] => [`${r.agent} on ${ticketLabel(r.ticket)}`, r.cost]),
    overall: usd(overall),
  };
}
