import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getJson, putJson } from "@/api/client";
import { useChosenProject } from "@/api/projects";
import type { ApprovalModeBody } from "@/api/types";
import { Button } from "@/components/ui/button";

type Mode = ApprovalModeBody["approval_mode"];

/** Header switch for the chosen project's Approval mode, Auto or Manual (REQ-72). */
export function ApprovalModeSwitch() {
  const queryClient = useQueryClient();
  const { project } = useChosenProject();
  const path = `/api/projects/${encodeURIComponent(project ?? "")}/approval-mode`;
  const state = useQuery({
    queryKey: ["approval-mode", project],
    queryFn: () => getJson<ApprovalModeBody>(path),
    enabled: project !== null,
  });
  const toggle = useMutation({
    mutationFn: (mode: Mode) => putJson<ApprovalModeBody>(path, { approval_mode: mode }),
    onSuccess: (data) => {
      queryClient.setQueryData(["approval-mode", project], data);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });
  if (project === null) return null;
  const manual = state.data?.approval_mode === "manual";
  return (
    <div className="flex items-center gap-2">
      {toggle.isError && <span className="text-tone-danger-fg text-sm">{toggle.error.message}</span>}
      <Button
        variant={manual ? "default" : "outline"}
        size="sm"
        aria-pressed={manual}
        title={`Approval mode of ${project}`}
        disabled={!state.isSuccess || toggle.isPending}
        onClick={() => toggle.mutate(manual ? "auto" : "manual")}
      >
        {`Approval: ${manual ? "Manual" : "Auto"}`}
      </Button>
    </div>
  );
}
