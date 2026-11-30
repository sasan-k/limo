import { FolderGit2, Plus, X } from "lucide-react";
import { useState } from "react";

import { useChosenProject } from "@/api/projects";
import type { Project } from "@/api/types";
import { ApprovalModeSwitch } from "@/components/ApprovalModeSwitch";
import { ErrorNote, Loading } from "@/components/Notice";
import { AddProjectForm } from "@/components/settings/AddProjectForm";
import { DefaultBranchForm } from "@/components/settings/DefaultBranchForm";
import { RemoveProject } from "@/components/settings/RemoveProject";
import { RepoChecks } from "@/components/settings/RepoChecks";
import { Fact, SettingsSection } from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/button";
import { formatTime } from "@/lib/format";

const HOST_LABEL: Record<Project["host"], string> = { github: "GitHub", gitlab: "GitLab" };

function ProjectList(props: {
  projects: Project[];
  chosen: string | null;
  onSelect: (name: string) => void;
}) {
  return (
    <ul aria-label="projects" className="-mx-4 flex flex-col">
      {props.projects.map((p) => (
        <li key={p.id} className="border-b border-border last:border-b-0">
          <button
            type="button"
            aria-current={p.name === props.chosen ? "true" : undefined}
            className="hover:bg-muted aria-[current=true]:bg-accent-soft focus-visible:ring-ring flex w-full items-center justify-between gap-3 px-4 py-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-inset"
            onClick={() => props.onSelect(p.name)}
          >
            <span className="text-sm font-medium">{p.name}</span>
            <span className="text-muted-foreground min-w-0 truncate font-mono text-xs">{p.git_url}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function RepoSettings({ project }: { project: Project }) {
  return (
    <SettingsSection
      title={`Repository · ${project.name}`}
      description="Where Limo clones, branches and opens merge requests."
    >
      <dl>
        <Fact label="Git URL" value={project.git_url} />
        <Fact label="Host" value={HOST_LABEL[project.host]} />
        <Fact label="Default branch" value={project.default_branch} />
        <Fact label="Workspace" value={project.workspace} />
        <Fact label="Added" value={formatTime(project.created_at)} />
      </dl>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-medium">Approval mode</span>
        <ApprovalModeSwitch />
      </div>
      <RepoChecks key={`checks-${project.name}`} project={project.name} />
      <DefaultBranchForm
        key={`${project.name}-${project.default_branch}`}
        project={project.name}
        current={project.default_branch}
      />
      <RemoveProject key={`remove-${project.name}`} project={project.name} />
    </SettingsSection>
  );
}

function ProjectsSection(props: {
  list: Project[];
  chosen: string | null;
  onSelect: (name: string) => void;
}) {
  const [adding, setAdding] = useState(false);
  const empty = props.list.length === 0;
  const toggle = (
    <Button variant={adding ? "ghost" : "default"} size="sm" onClick={() => setAdding(!adding)}>
      {adding ? <X aria-hidden /> : <Plus aria-hidden />}
      {adding ? "Cancel" : "Add project"}
    </Button>
  );
  const added = (name: string) => {
    setAdding(false);
    props.onSelect(name);
  };
  return (
    <SettingsSection
      title="Projects"
      description="Each project is a git repo Limo works on."
      actions={toggle}
    >
      {empty && !adding && (
        <p className="text-muted-foreground flex items-center gap-2 text-sm">
          <FolderGit2 aria-hidden className="size-4" />
          No projects yet. Add the git repo Limo should work on.
        </p>
      )}
      {(adding || empty) && <AddProjectForm onAdded={added} />}
      {!empty && <ProjectList projects={props.list} chosen={props.chosen} onSelect={props.onSelect} />}
    </SettingsSection>
  );
}

/** Projects: the list (picks the project the rest of the app shows), Add project, and the chosen one's repo. */
export function ProjectSettings() {
  const { projects, project, setProject } = useChosenProject();
  if (projects.isPending) return <Loading label="Loading projects" />;
  if (projects.isError)
    return <ErrorNote message="Could not load projects." onRetry={() => void projects.refetch()} />;
  const chosen = projects.data.find((p) => p.name === project);
  return (
    <>
      <ProjectsSection list={projects.data} chosen={project} onSelect={setProject} />
      {chosen && <RepoSettings project={chosen} />}
    </>
  );
}
