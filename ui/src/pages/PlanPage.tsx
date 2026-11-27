import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { getJson } from "@/api/client";
import { useChosenProject } from "@/api/projects";
import type { Requirement } from "@/api/types";
import { IntakeForm } from "@/components/IntakeForm";
import { RequirementView } from "@/components/RequirementView";
import { Select } from "@/components/Select";
import { StatusBadge } from "@/components/StatusBadge";

function RequirementList(props: {
  items: Requirement[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  if (props.items.length === 0) return <p className="text-muted-foreground text-sm">No requirements yet.</p>;
  return (
    <ul aria-label="requirements" className="flex flex-col gap-1">
      {props.items.map((r) => (
        <li key={r.id}>
          <button
            type="button"
            aria-current={r.id === props.selected ? "true" : undefined}
            className="flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted aria-[current=true]:bg-muted"
            onClick={() => props.onSelect(r.id)}
          >
            <span className="truncate">
              <span className="font-medium">{r.id}</span> {r.title}
            </span>
            <StatusBadge status={r.status} />
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Requirements to tickets, by hand: intake, the list of requirement documents, and Create tickets. */
export function PlanPage() {
  const { projects, names, project, setProject } = useChosenProject();
  const [selected, setSelected] = useState<string | null>(null);
  const list = useQuery({
    queryKey: ["requirements", project],
    queryFn: () => getJson<Requirement[]>(`/api/projects/${encodeURIComponent(project ?? "")}/requirements`),
    enabled: project !== null,
  });
  if (projects.isPending) return <p className="text-muted-foreground">Loading projects…</p>;
  if (projects.isError) return <p className="text-destructive">Could not load projects.</p>;
  if (project === null) return <p className="text-muted-foreground">No projects yet.</p>;
  const current = list.data?.some((r) => r.id === selected) ? selected : null;
  return (
    <div className="flex flex-col gap-4">
      <Select
        label="Project"
        value={project}
        options={names}
        onChange={(name) => {
          setProject(name);
          setSelected(null);
        }}
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(18rem,1fr)_2fr]">
        <div className="flex flex-col gap-6">
          <IntakeForm project={project} onSaved={setSelected} />
          {list.isError && <p className="text-destructive">{list.error.message}</p>}
          {list.data && <RequirementList items={list.data} selected={current} onSelect={setSelected} />}
        </div>
        {current ? (
          <RequirementView project={project} id={current} onDeleted={() => setSelected(null)} />
        ) : (
          <p className="text-muted-foreground text-sm">Pick a requirement to read it.</p>
        )}
      </div>
    </div>
  );
}
