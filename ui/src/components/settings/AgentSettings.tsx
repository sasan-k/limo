import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { AgentCard } from "@/api/types";
import { ContextAuditSwitch } from "@/components/ContextAuditSwitch";
import { DocsSwitch } from "@/components/DocsSwitch";
import { TriageSwitch } from "@/components/TriageSwitch";
import { ModelPicker } from "@/components/ModelPicker";
import { ErrorNote, Loading } from "@/components/Notice";
import { ModelListBar } from "@/components/settings/ModelListBar";
import { SettingsSection } from "@/components/settings/SettingsSection";
import { agentName } from "@/lib/agentName";
import { AgentIcon } from "@/lib/icons";

/** Every agent's model (saved at once, used from its next run), the triage and context-audit switches. */
export function AgentSettings() {
  const cards = useQuery({
    queryKey: ["agent-cards"],
    queryFn: () => getJson<AgentCard[]>("/api/agent-cards"),
  });
  return (
    <SettingsSection
      title="Agents"
      description="The model each agent runs on, from its next run. Triage sends MR feedback, questions and stalled MRs to the resolver before you. Docs keeps the user guide in step with each change. The context audit records every session."
      actions={
        <div className="flex items-center gap-2">
          <DocsSwitch />
          <TriageSwitch />
          <ContextAuditSwitch />
        </div>
      }
    >
      {cards.isPending && <Loading label="Loading agents" />}
      {cards.isError && <ErrorNote message="Could not load agents." onRetry={() => void cards.refetch()} />}
      <ModelListBar />
      {cards.isSuccess && (
        <ul aria-label="agent models" className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
          {cards.data.map((c) => (
            <li key={c.agent} className="flex items-center justify-between gap-3 py-1">
              <span className="flex items-center gap-2 text-sm font-medium capitalize">
                <AgentIcon agent={c.agent} className="text-muted-foreground size-4" />
                {agentName(c.agent)}
              </span>
              <ModelPicker agent={c.agent} model={c.model} />
            </li>
          ))}
        </ul>
      )}
    </SettingsSection>
  );
}
