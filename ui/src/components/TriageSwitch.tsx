import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getJson, putJson } from "@/api/client";
import type { TriageSwitch as TriageState } from "@/api/types";
import { Button } from "@/components/ui/button";

const PATH = "/api/triage";

/** Turns triage on or off: while on, new MR feedback, a fix pass's questions and a stalled MR go to the
 * triage judge and the resolver before any person. Read live by the engine; on by default. */
export function TriageSwitch() {
  const queryClient = useQueryClient();
  const state = useQuery({ queryKey: ["triage"], queryFn: () => getJson<TriageState>(PATH) });
  const toggle = useMutation({
    mutationFn: (enabled: boolean) => putJson<TriageState>(PATH, { enabled }),
    onSuccess: (data) => queryClient.setQueryData(["triage"], data),
  });
  const on = state.data?.enabled === true;
  return (
    <div className="flex items-center gap-2">
      {toggle.isError && <span className="text-tone-danger-fg text-sm">{toggle.error.message}</span>}
      <Button
        variant={on ? "default" : "outline"}
        size="sm"
        aria-pressed={on}
        title="New MR feedback, a fix pass's questions and a stalled MR go to triage and the resolver before you"
        disabled={!state.isSuccess || toggle.isPending}
        onClick={() => toggle.mutate(!on)}
      >
        {`Triage: ${on ? "On" : "Off"}`}
      </Button>
    </div>
  );
}
