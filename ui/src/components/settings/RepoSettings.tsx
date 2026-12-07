import { Plus, X } from "lucide-react";
import { useState } from "react";

import { useRepos } from "@/api/projects";
import type { Repo } from "@/api/types";
import { ErrorNote, Loading } from "@/components/Notice";
import { AddRepoForm } from "@/components/settings/AddRepoForm";
import { AutoMergeSwitch } from "@/components/settings/AutoMergeSwitch";
import { CommitAuthorForm } from "@/components/settings/CommitAuthorForm";
import { LabelsForm, ReviewersForm } from "@/components/settings/ReviewersForm";
import { repoPath } from "@/components/settings/ConnectionChecks";
import { DefaultBranchForm } from "@/components/settings/DefaultBranchForm";
import { RemoveWithConfirm } from "@/components/settings/RemoveWithConfirm";
import { RepoChecks } from "@/components/settings/RepoChecks";
import { Fact, SettingsSection } from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/button";
import { formatTime } from "@/lib/format";

const HOST_LABEL: Record<Repo["host"], string> = { github: "GitHub", gitlab: "GitLab" };

/** How Limo opens and asks for review on this repo's MRs: reviewers, labels, auto-merge. */
function MrSettings({ project, repo }: { project: string; repo: string }) {
  return (
    <>
      <ReviewersForm project={project} repo={repo} />
      <LabelsForm project={project} repo={repo} />
      <AutoMergeSwitch project={project} repo={repo} />
    </>
  );
}

function RepoCard({ project, repo }: { project: string; repo: Repo }) {
  return (
    <article
      aria-label={`repo ${repo.name}`}
      className="flex flex-col gap-3 border-b border-border pb-4 last:border-b-0 last:pb-0"
    >
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        {repo.name}
        {repo.primary && (
          <span className="text-muted-foreground text-xs font-normal">first repo · holds work/</span>
        )}
      </h3>
      <dl>
        <Fact label="Git URL" value={repo.git_url} />
        <Fact label="Host" value={HOST_LABEL[repo.host]} />
        <Fact label="Default branch" value={repo.default_branch} />
        <Fact label="Workspace" value={repo.workspace} />
        <Fact label="Added" value={formatTime(repo.created_at)} />
      </dl>
      <RepoChecks project={project} repo={repo.name} />
      <DefaultBranchForm
        key={`${repo.name}-${repo.default_branch}`}
        project={project}
        repo={repo.name}
        current={repo.default_branch}
      />
      <CommitAuthorForm project={project} repo={repo.name} />
      <MrSettings project={project} repo={repo.name} />
      {!repo.primary && (
        <RemoveWithConfirm
          name={repo.name}
          what="repo"
          path={repoPath(project, repo.name)}
          note="Deletes its local workspace from Limo. The remote repo stays as it is."
        />
      )}
    </article>
  );
}

/** The project's repos (its first repo first), each with its settings; Add repo clones another one. Plan
 * picks the repo each ticket changes. */
export function RepoSettings({ project }: { project: string }) {
  const [adding, setAdding] = useState(false);
  const repos = useRepos(project);
  const toggle = (
    <Button variant={adding ? "ghost" : "outline"} size="sm" onClick={() => setAdding(!adding)}>
      {adding ? <X aria-hidden /> : <Plus aria-hidden />}
      {adding ? "Cancel" : "Add repo"}
    </Button>
  );
  return (
    <SettingsSection
      title="Repositories"
      description="Each repo keeps its own context/. Plan picks the repo every ticket changes."
      actions={toggle}
    >
      {adding && (
        <AddRepoForm
          kind="repo"
          path={`/api/projects/${encodeURIComponent(project)}/repos`}
          onAdded={() => setAdding(false)}
        />
      )}
      {repos.isPending && <Loading label="Loading repos" />}
      {repos.isError && <ErrorNote message="Could not load repos." onRetry={() => void repos.refetch()} />}
      {repos.data?.map((repo) => (
        <RepoCard key={repo.name} project={project} repo={repo} />
      ))}
    </SettingsSection>
  );
}
