import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { AgentCard } from "@/api/types";

/** What one working agent is on: "build · TKT-3", "spec · RQ-2", or just "architecture". */
function on(card: AgentCard): string {
  const subject = card.ticket ?? card.requirement ?? null;
  return subject ? `${card.agent} · ${subject}` : card.agent;
}

/** A glowing, pulsing badge in the top bar while any agent works (in the info blue every working agent and
 * ticket glows in); it names the agent, or counts them, and opens the Agents page. Hidden when all idle. */
export function WorkingBadge({ onOpen }: { onOpen: () => void }) {
  const cards = useQuery({
    queryKey: ["agent-cards"],
    queryFn: () => getJson<AgentCard[]>("/api/agent-cards"),
  });
  const working = (cards.data ?? []).filter((c) => c.state === "active");
  if (working.length === 0) return null;
  const label = working.length === 1 ? on(working[0]) : `${working.length} agents working`;
  return (
    <button
      type="button"
      aria-label={`Agents working: ${working.map(on).join(", ")}`}
      title={working.map(on).join("\n")}
      onClick={onOpen}
      className="glow-active bg-tone-info-bg text-tone-info-fg inline-flex h-8 items-center gap-2 rounded-full px-3 text-xs font-medium"
    >
      <span aria-hidden className="relative flex size-2">
        <span className="bg-tone-info-solid absolute inline-flex size-full rounded-full opacity-75 motion-safe:animate-ping" />
        <span className="bg-tone-info-solid relative inline-flex size-2 rounded-full" />
      </span>
      {label}
    </button>
  );
}
