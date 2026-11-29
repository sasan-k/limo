import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";

import { getJson } from "@/api/client";
import type { Requirement } from "@/api/types";
import { IntakeForm } from "@/components/IntakeForm";
import { ErrorNote } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { ProjectGate } from "@/components/ProjectGate";
import { RequirementView } from "@/components/RequirementView";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { PAGE_ICON } from "@/lib/icons";

function RequirementList(props: {
  items: Requirement[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  if (props.items.length === 0)
    return <p className="text-muted-foreground px-3 py-4 text-sm">No requirements yet.</p>;
  return (
    <ul aria-label="requirements" className="flex flex-col">
      {props.items.map((r) => (
        <li key={r.id} className="border-b border-border last:border-b-0">
          <button
            type="button"
            aria-current={r.id === props.selected ? "true" : undefined}
            className="hover:bg-muted aria-[current=true]:bg-accent-soft focus-visible:ring-ring flex w-full flex-col gap-1 px-3 py-2.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-inset"
            onClick={() => props.onSelect(r.id)}
          >
            <span className="flex items-center justify-between gap-2">
              <span className="text-muted-foreground font-mono text-xs">{r.id}</span>
              <StatusBadge kind="requirement" status={r.status} />
            </span>
            <span className="truncate text-sm font-medium">{r.title}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function PlanBody({ project }: { project: string }) {
  const [selected, setSelected] = useState<string | null>(null);
  const list = useQuery({
    queryKey: ["requirements", project],
    queryFn: () => getJson<Requirement[]>(`/api/projects/${encodeURIComponent(project)}/requirements`),
  });
  const current = list.data?.some((r) => r.id === selected) ? selected : null;
  return (
    <div className="grid gap-6 lg:grid-cols-[20rem_minmax(0,1fr)] lg:items-start">
      <section
        aria-label="requirement documents"
        className="bg-card overflow-hidden rounded-lg shadow-xs"
      >
        <div className="flex items-center justify-between border-b border-border px-3 py-2">
          <h2 className="text-sm font-semibold">Requirements</h2>
          <Button size="sm" variant="ghost" onClick={() => setSelected(null)}>
            <Plus aria-hidden />
            New
          </Button>
        </div>
        {list.isError && <ErrorNote message={list.error.message} onRetry={() => void list.refetch()} />}
        {list.data && <RequirementList items={list.data} selected={current} onSelect={setSelected} />}
      </section>
      <div className="bg-card min-w-0 rounded-lg shadow-xs p-5">
        {current ? (
          <RequirementView project={project} id={current} onDeleted={() => setSelected(null)} />
        ) : (
          <IntakeForm project={project} onSaved={setSelected} />
        )}
      </div>
    </div>
  );
}

/** Requirements to tickets, by hand: intake, the list of requirement documents, and Create tickets. */
export function PlanPage() {
  return (
    <>
      <PageHeader
        icon={PAGE_ICON.Plan}
        title="Plan"
        description="Write requirement documents and turn them into tickets."
      />
      <ProjectGate>{(project) => <PlanBody project={project} />}</ProjectGate>
    </>
  );
}
