import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getJson, postJson } from "@/api/client";
import type { Diagnosis, Run } from "@/api/types";

function base(project: string, ticket: string): string {
  return `/api/projects/${encodeURIComponent(project)}/board/${encodeURIComponent(ticket)}/troubleshoot`;
}

const active = (run: Run | null | undefined) => run?.status === "queued" || run?.status === "running";

/** The ticket's latest Diagnose run and its diagnosis; checked every 5 s while the run is under way. */
export function useDiagnosis(project: string, ticket: string) {
  return useQuery({
    queryKey: ["diagnosis", project, ticket],
    queryFn: () => getJson<Diagnosis>(`${base(project, ticket)}/diagnosis`),
    refetchInterval: (q) => (active(q.state.data?.run) ? 5000 : false),
  });
}

/** Diagnose: start the troubleshooter agent on the ticket. */
export function useDiagnose(project: string, ticket: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => postJson<Run>(`${base(project, ticket)}/diagnose`, {}),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["diagnosis", project, ticket] }),
  });
}

export { active as diagnosing };
