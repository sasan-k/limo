import { useMutation, useQueryClient } from "@tanstack/react-query";

import { postJson } from "@/api/client";
import type { TicketDetail } from "@/api/types";

export function useStartBuild(project: string, id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      postJson<{ reason: string }>(
        `/api/projects/${encodeURIComponent(project)}/tickets/${encodeURIComponent(id)}/build`,
        {},
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["board", project] });
    },
  });
}

/** Whether Start build applies: a planned ticket never built and with no run under way ("offer"), one a
 * person already started ("started"), or neither (null). `waiting`: tickets it depends on not done yet. */
export function startBuildState(detail: TicketDetail): "offer" | "started" | null {
  const { ticket } = detail;
  const running = detail.runs.some((r) => r.status === "queued" || r.status === "running");
  if (ticket.status !== "planned" || running) return null;
  if (detail.started) return "started";
  return ticket.build_tries > 0 ? null : "offer";
}
