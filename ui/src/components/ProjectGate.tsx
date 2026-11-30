import { FolderGit2 } from "lucide-react";
import type { ReactNode } from "react";

import { useChosenProject } from "@/api/projects";
import { EmptyState, ErrorNote, Loading } from "@/components/Notice";

/** Renders its children for the chosen project, once projects have loaded; remounts them on a switch. */
export function ProjectGate({ children }: { children: (project: string) => ReactNode }) {
  const { projects, project } = useChosenProject();
  if (projects.isPending) return <Loading label="Loading projects" />;
  if (projects.isError)
    return <ErrorNote message="Could not load projects." onRetry={() => void projects.refetch()} />;
  if (project === null)
    return <EmptyState icon={FolderGit2}>No projects yet. Add one in Settings.</EmptyState>;
  return (
    <div key={project} className="contents">
      {children(project)}
    </div>
  );
}
