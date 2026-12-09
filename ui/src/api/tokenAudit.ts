import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getJson, postJson } from "@/api/client";
import type { AuditAnalysis, Run, TokenAudit } from "@/api/types";

function base(project: string, scope: string): string {
  return `/api/projects/${encodeURIComponent(project)}/token-audit/${encodeURIComponent(scope)}`;
}

/** The rules-based token audit of one ticket (TKT-n) or requirement (RQ-n). */
export function useTokenAudit(project: string, scope: string) {
  return useQuery({
    queryKey: ["token-audit", project, scope],
    queryFn: () => getJson<TokenAudit>(base(project, scope)),
    enabled: scope !== "",
  });
}

/** The auditor agent's latest run on the scope and its report. */
export function useAuditAnalysis(project: string, scope: string) {
  return useQuery({
    queryKey: ["token-audit-analysis", project, scope],
    queryFn: () => getJson<AuditAnalysis>(`${base(project, scope)}/analysis`),
    enabled: scope !== "",
  });
}

/** Analyze: start the auditor agent on the scope. */
export function useAnalyze(project: string, scope: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => postJson<Run>(`${base(project, scope)}/analysis`, {}),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["token-audit-analysis"] }),
  });
}
