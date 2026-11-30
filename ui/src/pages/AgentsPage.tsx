import { useQuery } from "@tanstack/react-query";
import { Coffee } from "lucide-react";

import { getJson } from "@/api/client";
import type { AgentCard as AgentCardData } from "@/api/types";
import { AgentCard } from "@/components/AgentCard";
import { AgentRuns } from "@/components/AgentRuns";
import { ContextAuditSwitch } from "@/components/ContextAuditSwitch";
import { ErrorNote, Loading } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { PAGE_ICON } from "@/lib/icons";

/** Stuck agents first among the rest: they need a human. */
const REST_ORDER: Record<AgentCardData["state"], number> = { stuck: 0, active: 1, idle: 2 };

function Working({ cards }: { cards: AgentCardData[] }) {
  return (
    <section aria-label="working now" className="flex flex-col gap-3">
      <h2 className="text-sm font-semibold">Working now</h2>
      {cards.length === 0 ? (
        <p className="text-muted-foreground flex items-center gap-2 rounded-sm border border-dashed border-border px-3 py-4 text-sm">
          <Coffee aria-hidden className="size-4" />
          No agent is working.
        </p>
      ) : (
        <div className="grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(19rem,1fr))]">
          {cards.map((card) => (
            <AgentCard key={card.agent} card={card} working />
          ))}
        </div>
      )}
    </section>
  );
}

function Rest({ cards }: { cards: AgentCardData[] }) {
  const sorted = [...cards].sort((a, b) => REST_ORDER[a.state] - REST_ORDER[b.state]);
  return (
    <section aria-label="agents" className="flex flex-col gap-3">
      <h2 className="text-sm font-semibold">All agents</h2>
      <div className="grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(16rem,1fr))]">
        {sorted.map((card) => (
          <AgentCard key={card.agent} card={card} />
        ))}
      </div>
    </section>
  );
}

function Cards() {
  const cards = useQuery({
    queryKey: ["agent-cards"],
    queryFn: () => getJson<AgentCardData[]>("/api/agent-cards"),
  });
  if (cards.isPending) return <Loading label="Loading agents" />;
  if (cards.isError)
    return <ErrorNote message="Could not load agents." onRetry={() => void cards.refetch()} />;
  return (
    <div className="flex flex-col gap-6">
      <Working cards={cards.data.filter((c) => c.state === "active")} />
      <Rest cards={cards.data.filter((c) => c.state !== "active")} />
      <AgentRuns />
    </div>
  );
}

/** Agents working now on top (larger, glowing); below, every other agent (stuck first), then every run newest first. */
export function AgentsPage() {
  return (
    <>
      <PageHeader
        icon={PAGE_ICON.Agents}
        title="Agents"
        description="What each agent is doing now, what it cost, and every run newest first. Pick a model on any card."
        actions={<ContextAuditSwitch />}
      />
      <Cards />
    </>
  );
}
