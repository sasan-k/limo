import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PlugZap, RefreshCw } from "lucide-react";

import { getJson, postJson } from "@/api/client";
import type { ConnectionReport, SyncResult } from "@/api/types";
import { ConnectionChecks, repoPath } from "@/components/settings/ConnectionChecks";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

function syncMessage(result: SyncResult): string {
  if (result.pulled === 0) return `Already up to date with ${result.default_branch}.`;
  const commits = result.pulled === 1 ? "1 commit" : `${result.pulled} commits`;
  return `Pulled ${commits} from ${result.default_branch}.`;
}

/** Test connection (git remote, host API, push access) and Sync workspace (fast-forward to origin). */
export function RepoChecks({ project, repo }: { project: string; repo: string }) {
  const queryClient = useQueryClient();
  const check = useMutation({
    mutationFn: () => getJson<ConnectionReport>(repoPath(project, repo, "connection")),
  });
  const sync = useMutation({
    mutationFn: () => postJson<SyncResult>(repoPath(project, repo, "sync"), {}),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["architecture"] }),
  });
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="outline" size="sm" disabled={check.isPending} onClick={() => check.mutate()}>
          <PlugZap aria-hidden />
          {check.isPending ? "Testing…" : "Test connection"}
        </Button>
        <Button variant="outline" size="sm" disabled={sync.isPending} onClick={() => sync.mutate()}>
          <RefreshCw aria-hidden className={cn(sync.isPending && "animate-spin")} />
          Sync workspace
        </Button>
      </div>
      {check.data && <ConnectionChecks checks={check.data.checks} />}
      {check.isError && <p className="text-tone-danger-fg text-sm">{check.error.message}</p>}
      {sync.data && <p className="text-sm">{syncMessage(sync.data)}</p>}
      {sync.isError && <p className="text-tone-danger-fg text-sm">{sync.error.message}</p>}
    </div>
  );
}
