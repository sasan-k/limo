import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getJson, putJson } from "@/api/client";
import type { RunnerSwitch as RunnerSwitchState } from "@/api/types";
import { cn } from "@/lib/utils";

/** Header switch that turns the runner on and off; the engine starts with it off (REQ-46). */
export function RunnerSwitch() {
  const queryClient = useQueryClient();
  const state = useQuery({ queryKey: ["runner"], queryFn: () => getJson<RunnerSwitchState>("/api/runner") });
  const toggle = useMutation({
    mutationFn: (enabled: boolean) => putJson<RunnerSwitchState>("/api/runner", { enabled }),
    onSuccess: (data) => queryClient.setQueryData(["runner"], data),
  });
  const on = state.data?.enabled === true;
  return (
    <div className="flex items-center gap-2">
      {toggle.isError && <span className="text-tone-danger-fg text-sm">{toggle.error.message}</span>}
      <button
        type="button"
        aria-pressed={on}
        disabled={!state.isSuccess || toggle.isPending}
        onClick={() => toggle.mutate(!on)}
        className="hover:bg-muted focus-visible:ring-ring inline-flex h-8 items-center gap-2 rounded-md px-2 text-sm font-medium outline-none focus-visible:ring-2 disabled:opacity-50"
      >
        <span
          aria-hidden
          className={cn(
            "relative h-[18px] w-8 rounded-full transition-colors",
            on ? "bg-tone-success-solid" : "bg-tone-neutral-solid",
          )}
        >
          <span
            className={cn(
              "bg-background absolute top-0.5 size-3.5 rounded-full shadow-sm transition-[left]",
              on ? "left-4" : "left-0.5",
            )}
          />
        </span>
        Runner {on ? "on" : "off"}
      </button>
    </div>
  );
}
