import { useQueryClient, type QueryKey } from "@tanstack/react-query";
import { useEffect } from "react";

/** SSE event type → REST queries it invalidates (api.md › SSE events; REST stays the truth). */
export const INVALIDATES: Record<string, QueryKey[]> = {
  "run.started": [["agent-cards"], ["agent-runs"], ["architecture"], ["token-audit-analysis"]],
  "run.updated": [["agent-cards"], ["board"]],
  "run.finished": [
    ["agent-cards"],
    ["agent-runs"],
    ["board"],
    ["inbox"],
    ["costs"],
    ["costs-total"],
    ["requirements"],
    ["requirement"],
    ["architecture"],
    ["approval"],
    ["resolver-audit"],
    ["token-audit"],
    ["token-audit-analysis"],
  ],
  "incident.opened": [["agent-cards"], ["board"], ["inbox"], ["resolver-audit"]],
  "cost.updated": [["agent-cards"], ["agent-runs"], ["costs"], ["costs-total"]],
  "ticket.changed": [["board"], ["inbox"], ["approval"], ["resolver-audit"]],
  "prompt.saved": [["prompt"], ["prompt-history"]],
  "requirement.changed": [["requirements"], ["requirement"], ["inbox"]],
};

/** Opens one EventSource on /api/events and refetches the matching queries on each event. */
export function useLiveEvents(): void {
  const queryClient = useQueryClient();
  useEffect(() => {
    const source = new EventSource("/api/events");
    for (const [type, keys] of Object.entries(INVALIDATES)) {
      source.addEventListener(type, () => {
        for (const queryKey of keys) void queryClient.invalidateQueries({ queryKey });
      });
    }
    return () => source.close();
  }, [queryClient]);
}
