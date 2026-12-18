import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getJson, putJson } from "@/api/client";
import { useChosenProject } from "@/api/projects";
import type { ApprovalModeBody } from "@/api/types";
import { SwitchButton } from "@/components/EngineSwitch";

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
    <SwitchButton
      on={manual}
      text={`Approval: ${manual ? "Manual" : "Auto"}`}
      title={`Approval mode of ${project}`}
      error={toggle.isError ? toggle.error.message : null}
      disabled={!state.isSuccess || toggle.isPending}
      onToggle={() => toggle.mutate(manual ? "auto" : "manual")}
    />
  );
}
