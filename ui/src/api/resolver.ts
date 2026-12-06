import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { ResolverAudit } from "@/api/types";

/** The resolver audit of a project (or one ticket), newest first. */
export function useResolverAudit(project: string, ticket?: string) {
  const query = ticket ? `?ticket=${encodeURIComponent(ticket)}` : "";
  return useQuery({
    queryKey: ["resolver-audit", project, ticket ?? ""],
    queryFn: () =>
      getJson<ResolverAudit[]>(`/api/projects/${encodeURIComponent(project)}/resolver-audit${query}`),
  });
}
