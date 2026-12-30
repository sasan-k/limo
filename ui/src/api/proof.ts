import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { TicketProof } from "@/api/types";

const proofPath = (project: string, ticket: string) =>
  `/api/projects/${encodeURIComponent(project)}/tickets/${encodeURIComponent(ticket)}/proof`;

/** Where one evidence file of a QA round is served. */
export const evidenceUrl = (project: string, ticket: string, round: number, file: string) =>
  `${proofPath(project, ticket)}/${round}/${encodeURIComponent(file)}`;

/** The ticket's QA proof (its newest round, or `round`) and last user guide change. */
export function useProof(project: string, ticket: string, round?: string) {
  return useQuery({
    queryKey: ["board", project, "proof", ticket, round ?? "latest"],
    queryFn: () =>
      getJson<TicketProof>(proofPath(project, ticket) + (round === undefined ? "" : `?round=${round}`)),
  });
}
