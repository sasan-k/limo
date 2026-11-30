import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, CircleX, PlugZap, RefreshCw } from "lucide-react";

import { getJson, postJson } from "@/api/client";
import type { ConnectionCheck, ConnectionReport, SyncResult } from "@/api/types";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const CHECK_LABEL: Record<ConnectionCheck["name"], string> = {
  git: "Git remote",
  host: "Host API",
  push: "Push access",
};

function projectPath(project: string, rest: string): string {
  return `/api/projects/${encodeURIComponent(project)}/${rest}`;
}

function CheckRow({ check }: { check: ConnectionCheck }) {
  const Icon = check.ok ? CircleCheck : CircleX;
  return (
    <li className="flex items-start gap-2 text-sm">
      <Icon
        aria-hidden
        className={cn("mt-0.5 size-4 shrink-0", check.ok ? "text-tone-success-fg" : "text-tone-danger-fg")}
      />
      <span className="font-medium">{CHECK_LABEL[check.name]}</span>
      <span className="text-muted-foreground min-w-0 break-words">
        <span className="sr-only">{check.ok ? "ok: " : "failed: "}</span>
        {check.detail}
      </span>
    </li>
  );
}

function syncMessage(result: SyncResult): string {
  if (result.pulled === 0) return `Already up to date with ${result.default_branch}.`;
  const commits = result.pulled === 1 ? "1 commit" : `${result.pulled} commits`;
  return `Pulled ${commits} from ${result.default_branch}.`;
}

/** Test connection (git remote, host API, push access) and Sync workspace (fast-forward to origin). */
export function RepoChecks({ project }: { project: string }) {
  const queryClient = useQueryClient();
  const check = useMutation({
    mutationFn: () => getJson<ConnectionReport>(projectPath(project, "connection")),
  });
  const sync = useMutation({
    mutationFn: () => postJson<SyncResult>(projectPath(project, "sync"), {}),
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
      {check.data && (
        <ul aria-label="connection checks" className="flex flex-col gap-1.5">
          {check.data.checks.map((c) => (
            <CheckRow key={c.name} check={c} />
          ))}
        </ul>
      )}
      {check.isError && <p className="text-tone-danger-fg text-sm">{check.error.message}</p>}
      {sync.data && <p className="text-sm">{syncMessage(sync.data)}</p>}
      {sync.isError && <p className="text-tone-danger-fg text-sm">{sync.error.message}</p>}
    </div>
  );
}
