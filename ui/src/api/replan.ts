import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getJson, postJson } from "@/api/client";
import type { PlanWait } from "@/api/types";

function planUrl(project: string, id: string): string {
  return `/api/projects/${encodeURIComponent(project)}/tickets/${encodeURIComponent(id)}/plan`;
}

/** Re-plan now: plan a ticket that was sent back to Plan again, outside the active ticket limit. */
export function useReplan(project: string, id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => postJson<{ reason: string }>(planUrl(project, id), {}),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["board", project] });
      void queryClient.invalidateQueries({ queryKey: ["plan-wait", project, id] });
    },
  });
}

/** What the ticket's re-plan waits for; asked again while it waits (other tickets move meanwhile). */
export function usePlanWait(project: string, id: string, enabled: boolean) {
  return useQuery({
    queryKey: ["plan-wait", project, id],
    queryFn: () => getJson<PlanWait>(planUrl(project, id)),
    enabled,
    refetchInterval: 10_000,
  });
}
