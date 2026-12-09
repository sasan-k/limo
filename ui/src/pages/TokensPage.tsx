import { useQuery } from "@tanstack/react-query";
import { Crosshair, Gauge } from "lucide-react";
import { useState } from "react";

import { getJson } from "@/api/client";
import { useTokenAudit } from "@/api/tokenAudit";
import type { CostTotals } from "@/api/types";
import { EmptyState, ErrorNote, Loading } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { ProjectGate } from "@/components/ProjectGate";
import { Select } from "@/components/Select";
import { TokenAuditView } from "@/components/tokens/TokenAuditView";
import { PAGE_ICON } from "@/lib/icons";

const NONE = "";

/** Each requirement, then its tickets, as audit scopes. */
function useScopes(project: string) {
  const costs = useQuery({
    queryKey: ["costs", project],
    queryFn: () => getJson<CostTotals>(`/api/projects/${encodeURIComponent(project)}/costs`),
  });
  const options: string[] = [NONE];
  const labels: Record<string, string> = { [NONE]: "Pick a requirement or ticket" };
  for (const rq of costs.data?.per_requirement ?? []) {
    options.push(rq.requirement);
    labels[rq.requirement] =
      `${rq.requirement} · ${rq.title || "Untitled"} (${rq.cost ? `$${Number(rq.cost).toFixed(2)}` : ""})`;
    for (const t of rq.tickets) {
      options.push(t);
      labels[t] = `   ${t}`;
    }
  }
  return { options, labels };
}

function Audit({ project, scope }: { project: string; scope: string }) {
  const audit = useTokenAudit(project, scope);
  if (audit.isPending) return <Loading label="Auditing tokens" />;
  if (audit.isError) return <ErrorNote message={audit.error.message} onRetry={() => void audit.refetch()} />;
  if (audit.data.runs.length === 0)
    return <EmptyState icon={Gauge}>{scope} has no agent runs yet.</EmptyState>;
  return <TokenAuditView project={project} audit={audit.data} />;
}

function TokensBody({ project }: { project: string }) {
  const [scope, setScope] = useState(NONE);
  const { options, labels } = useScopes(project);
  return (
    <>
      <Select
        label="Audit"
        icon={Crosshair}
        value={scope}
        options={options}
        labels={labels}
        onChange={setScope}
      />
      {scope === NONE ? (
        <EmptyState icon={Gauge}>Pick a requirement or ticket to see where its tokens went.</EmptyState>
      ) : (
        <Audit project={project} scope={scope} />
      )}
    </>
  );
}

/** Token audit: where a requirement's or ticket's tokens went, what refreshed the cache, what was sent for
 * nothing, what cannot be told, and the auditor agent's causes and fixes. */
export function TokensPage() {
  return (
    <>
      <PageHeader
        icon={PAGE_ICON.Tokens}
        title="Tokens"
        description="Where a requirement's or ticket's tokens went, what refreshed the cache, and what to change."
      />
      <ProjectGate>{(project) => <TokensBody project={project} />}</ProjectGate>
    </>
  );
}
