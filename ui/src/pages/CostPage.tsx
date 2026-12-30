import { useQuery } from "@tanstack/react-query";
import { Bot, FileText, X } from "lucide-react";
import { useState } from "react";

import { getJson } from "@/api/client";
import type { CostOverall, CostTotals, RequirementCost } from "@/api/types";
import { CostTable } from "@/components/CostTable";
import { ErrorNote, Loading } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { RequirementCostTable } from "@/components/RequirementCostTable";
import { Select } from "@/components/Select";
import { Button } from "@/components/ui/button";
import { ALL, filterCosts, type CostFilter } from "@/lib/costFilter";
import { ProjectGate } from "@/components/ProjectGate";
import { formatUsd } from "@/lib/format";
import { PAGE_ICON } from "@/lib/icons";

function Filters(props: { costs: CostTotals; filter: CostFilter; onChange: (f: CostFilter) => void }) {
  const rqs = props.costs.per_requirement;
  const agents = [...new Set(props.costs.per_agent_ticket.map((r) => r.agent))].sort();
  const filtered = props.filter.requirement !== ALL || props.filter.agent !== ALL;
  return (
    <div role="group" aria-label="cost filters" className="flex flex-wrap items-center gap-3">
      <Select
        label="Requirement"
        icon={FileText}
        value={props.filter.requirement}
        options={[ALL, ...rqs.map((r) => r.requirement)]}
        labels={{
          [ALL]: "All requirements",
          ...Object.fromEntries(
            rqs.map((r) => [r.requirement, `${r.requirement} · ${r.title || "Untitled"}`]),
          ),
        }}
        onChange={(requirement) => props.onChange({ ...props.filter, requirement })}
      />
      <Select
        label="Agent"
        icon={Bot}
        value={props.filter.agent}
        options={[ALL, ...agents]}
        labels={{ [ALL]: "All agents" }}
        onChange={(agent) => props.onChange({ ...props.filter, agent })}
      />
      {filtered && (
        <Button variant="ghost" size="sm" onClick={() => props.onChange({ requirement: ALL, agent: ALL })}>
          <X aria-hidden />
          Clear filters
        </Button>
      )}
    </div>
  );
}

function Overall(props: { amount: string; requirement: RequirementCost | undefined; agent: string }) {
  const scope = [props.requirement?.requirement, props.agent === ALL ? undefined : props.agent]
    .filter(Boolean)
    .join(" · ");
  return (
    <div className="flex w-fit min-w-56 flex-col gap-1 rounded-lg bg-(image:--brand-gradient) px-5 py-4 text-white shadow-sm">
      <span className="text-xs font-medium tracking-wide uppercase">
        {scope ? `Overall · ${scope}` : "Overall"}
      </span>
      <span data-testid="cost-overall" className="font-mono text-2xl font-semibold tabular-nums">
        {formatUsd(props.amount)}
      </span>
      {props.requirement && (
        <span data-testid="cost-scope" className="text-xs">
          {props.requirement.status} · {props.requirement.tickets.length}{" "}
          {props.requirement.tickets.length === 1 ? "ticket" : "tickets"}
        </span>
      )}
    </div>
  );
}

/** What all projects cost together: ever, and since the 1st of this month (the sidebar's number). */
function AllProjects() {
  const total = useQuery({
    queryKey: ["costs-total"],
    queryFn: () => getJson<CostOverall>("/api/costs/total"),
  });
  const show = (usd: string | undefined) => (typeof usd === "string" ? formatUsd(usd) : "—");
  return (
    <div className="bg-card flex w-fit min-w-56 flex-col gap-1 rounded-lg px-5 py-4 shadow-sm">
      <span className="text-muted-foreground text-xs font-medium tracking-wide uppercase">
        All projects · total
      </span>
      <span data-testid="cost-all-projects" className="font-mono text-2xl font-semibold tabular-nums">
        {show(total.data?.overall)}
      </span>
      <span data-testid="cost-month" className="text-muted-foreground text-xs">
        {show(total.data?.month)} this month
      </span>
    </div>
  );
}

function Totals({ costs }: { costs: CostTotals }) {
  const [filter, setFilter] = useState<CostFilter>({ requirement: ALL, agent: ALL });
  const view = filterCosts(costs, filter);
  const requirement = costs.per_requirement.find((r) => r.requirement === filter.requirement);
  const pick = (rq: string) => setFilter({ ...filter, requirement: rq === filter.requirement ? ALL : rq });
  return (
    <div className="flex flex-col gap-6">
      <Filters costs={costs} filter={filter} onChange={setFilter} />
      <div className="flex flex-wrap gap-4">
        <Overall amount={view.overall} requirement={requirement} agent={filter.agent} />
        <AllProjects />
      </div>
      <RequirementCostTable rows={costs.per_requirement} selected={filter.requirement} onSelect={pick} />
      <div className="grid items-start gap-6 md:grid-cols-3">
        <CostTable title="Per agent" rows={view.perAgent} />
        <CostTable title="Per ticket" rows={view.perTicket} />
        <CostTable title="Per agent on ticket" rows={view.perAgentTicket} />
      </div>
    </div>
  );
}

function CostBody({ project }: { project: string }) {
  const costs = useQuery({
    queryKey: ["costs", project],
    queryFn: () => getJson<CostTotals>(`/api/projects/${encodeURIComponent(project)}/costs`),
  });
  if (costs.isPending) return <Loading label="Loading costs" />;
  if (costs.isError) return <ErrorNote message={costs.error.message} onRetry={() => void costs.refetch()} />;
  return <Totals costs={costs.data} />;
}

/** One project's cost: per requirement document (with its status), agent, ticket and agent on ticket,
 * filterable by requirement and agent; the overall tile follows the filter (REQ-44). */
export function CostPage() {
  return (
    <>
      <PageHeader
        icon={PAGE_ICON.Cost}
        title="Cost"
        description="What the agents have spent on this project, per requirement, agent and ticket."
      />
      <ProjectGate>{(project) => <CostBody project={project} />}</ProjectGate>
    </>
  );
}
