import { useQuery } from "@tanstack/react-query";
import { Archive, Plus } from "lucide-react";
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
  archived: boolean;
}) {
  if (props.items.length === 0)
    return (
      <p className="text-muted-foreground px-3 py-4 text-sm">
        {props.archived ? "No archived requirements." : "No requirements yet."}
      </p>
    );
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

function ListHeader(props: { archived: boolean; onArchived: (on: boolean) => void; onNew: () => void }) {
  return (
    <div className="flex items-center justify-between border-b border-border px-3 py-2">
      <h2 className="text-sm font-semibold">{props.archived ? "Archived" : "Requirements"}</h2>
      <div className="flex gap-1">
        <Button
          size="sm"
          variant={props.archived ? "outline" : "ghost"}
          aria-pressed={props.archived}
          onClick={() => props.onArchived(!props.archived)}
        >
          <Archive aria-hidden />
          Archived
        </Button>
        {!props.archived && (
          <Button size="sm" variant="ghost" onClick={props.onNew}>
            <Plus aria-hidden />
            New
          </Button>
        )}
      </div>
    </div>
  );
}

/** The selected requirement, or intake (none selected), or a hint in the archive. */
function PlanMain(props: {
  project: string;
  current: string | null;
  archived: boolean;
  onClear: () => void;
  onSelect: (id: string) => void;
  onRestored: () => void;
}) {
  if (props.current)
    return (
      <RequirementView
        project={props.project}
        id={props.current}
        onDeleted={props.onClear}
        onArchived={props.onClear}
        onRestored={props.onRestored}
      />
    );
  if (props.archived)
    return (
      <p className="text-muted-foreground text-sm">Pick an archived requirement to review or restore it.</p>
    );
  return <IntakeForm project={props.project} onSaved={props.onSelect} />;
}

/** The project's requirement documents: the live ones, or the archived ones. */
function useRequirements(project: string, archived: boolean) {
  const base = `/api/projects/${encodeURIComponent(project)}/requirements`;
  return useQuery({
    queryKey: ["requirements", project, archived],
    queryFn: () => getJson<Requirement[]>(archived ? `${base}?archived=true` : base),
  });
}

function PlanBody({ project }: { project: string }) {
  const [selected, setSelected] = useState<string | null>(null);
  const [archived, setArchived] = useState(false);
  const list = useRequirements(project, archived);
  const current = list.data?.some((r) => r.id === selected) ? selected : null;
  return (
    <div className="grid gap-6 lg:grid-cols-[20rem_minmax(0,1fr)] lg:items-start">
      <section aria-label="requirement documents" className="bg-card overflow-hidden rounded-lg shadow-xs">
        <ListHeader
          archived={archived}
          onArchived={(on) => {
            setArchived(on);
            setSelected(null);
          }}
          onNew={() => setSelected(null)}
        />
        {list.isError && <ErrorNote message={list.error.message} onRetry={() => void list.refetch()} />}
        {list.data && (
          <RequirementList
            items={[...list.data].reverse()}
            selected={current}
            onSelect={setSelected}
            archived={archived}
          />
        )}
      </section>
      <div className="bg-card min-w-0 rounded-lg shadow-xs p-5">
        <PlanMain
          project={project}
          current={current}
          archived={archived}
          onClear={() => setSelected(null)}
          onSelect={setSelected}
          onRestored={() => setArchived(false)}
        />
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
