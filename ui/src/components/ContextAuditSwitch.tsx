import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getJson, putJson } from "@/api/client";
import type { AuditSwitch } from "@/api/types";
import { Button } from "@/components/ui/button";

const PATH = "/api/context-audit";

/** Turns the context audit on or off: while on, every agent session's transcript is recorded (ADR-22). */
export function ContextAuditSwitch() {
  const queryClient = useQueryClient();
  const state = useQuery({ queryKey: ["context-audit"], queryFn: () => getJson<AuditSwitch>(PATH) });
  const toggle = useMutation({
    mutationFn: (enabled: boolean) => putJson<AuditSwitch>(PATH, { enabled }),
    onSuccess: (data) => queryClient.setQueryData(["context-audit"], data),
  });
  const on = state.data?.enabled === true;
  return (
    <div className="flex items-center gap-2">
      {toggle.isError && <span className="text-tone-danger-fg text-sm">{toggle.error.message}</span>}
      <Button
        variant={on ? "default" : "outline"}
        size="sm"
        aria-pressed={on}
        title="Record each agent session's full context, to see what fills it (run details › Context)"
        disabled={!state.isSuccess || toggle.isPending}
        onClick={() => toggle.mutate(!on)}
      >
        {`Context audit: ${on ? "On" : "Off"}`}
      </Button>
    </div>
  );
}
