import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getJson, putJson } from "@/api/client";
import type { AutoMerge } from "@/api/types";
import { repoPath } from "@/components/settings/ConnectionChecks";
import { Button } from "@/components/ui/button";

/** Whether Limo opens this repo's MRs with auto-merge on: the host merges each once its pipeline and
 * approvals pass. Open MRs get it on their next check. */
export function AutoMergeSwitch({ project, repo }: { project: string; repo: string }) {
  const path = repoPath(project, repo, "auto-merge");
  const queryKey = ["auto-merge", project, repo];
  const queryClient = useQueryClient();
  const state = useQuery({ queryKey, queryFn: () => getJson<AutoMerge>(path) });
  const toggle = useMutation({
    mutationFn: (auto_merge: boolean) => putJson<AutoMerge>(path, { auto_merge }),
    onSuccess: (data) => queryClient.setQueryData(queryKey, data),
  });
  const on = state.data?.auto_merge === true;
  return (
    <div className="flex flex-col gap-2">
      <div>
        <Button
          variant={on ? "default" : "outline"}
          size="sm"
          aria-pressed={on}
          disabled={!state.isSuccess || toggle.isPending}
          onClick={() => toggle.mutate(!on)}
        >
          {`Auto-merge: ${on ? "On" : "Off"}`}
        </Button>
      </div>
      <p className="text-muted-foreground text-xs">
        Opens this repo&apos;s MRs with auto-merge on: the host merges each once its pipeline passes and it is
        approved. Open MRs get it on their next check.
      </p>
      {state.isError && <p className="text-tone-danger-fg text-sm">{state.error.message}</p>}
      {toggle.isError && <p className="text-tone-danger-fg text-sm">{toggle.error.message}</p>}
    </div>
  );
}
