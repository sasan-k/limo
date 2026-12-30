import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { postJson } from "@/api/client";
import type { StepResult } from "@/api/types";
import { Button } from "@/components/ui/button";

type Target = { project: string; ticket: string };
type Action = "approve" | "reject" | "rerun-qa";
/** `rerunQa`: offer to try the same change again, without a new build. */
type Labels = { approve?: string; reject?: string; rerunQa?: boolean };
type ButtonsProps = Labels & {
  busy: boolean;
  canReject: boolean;
  error: string | null;
  onDecide: (action: Action) => void;
};

/** API path of one ticket. */
function ticketPath({ project, ticket }: Target): string {
  const p = encodeURIComponent;
  return `/api/projects/${p(project)}/tickets/${p(ticket)}`;
}

/** Posts approve, or reject with the trimmed note; then refreshes inbox, board and approval. */
function useDecision(target: Target, note: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (action: Action) => {
      const body = action === "reject" ? { note: note.trim() } : {};
      return postJson<StepResult>(`${ticketPath(target)}/${action}`, body);
    },
    onSuccess: () => {
      for (const queryKey of [["inbox"], ["board"], ["approval"]])
        void queryClient.invalidateQueries({ queryKey });
    },
  });
}

/** The reject note, at most 500 characters. */
function NoteField({ note, onChange }: { note: string; onChange: (note: string) => void }) {
  return (
    <label className="flex flex-col gap-1">
      Note
      <textarea
        className="border-border bg-background rounded-md border p-2"
        value={note}
        maxLength={500}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}

/** Approve and Reject buttons with the last error message. */
function DecisionButtons(props: ButtonsProps) {
  const { busy, canReject, error, onDecide } = props;
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button size="sm" disabled={busy} onClick={() => onDecide("approve")}>
        {props.approve ?? "Approve"}
      </Button>
      <Button size="sm" variant="outline" disabled={busy || !canReject} onClick={() => onDecide("reject")}>
        {props.reject ?? "Reject"}
      </Button>
      {props.rerunQa && (
        <Button size="sm" variant="outline" disabled={busy} onClick={() => onDecide("rerun-qa")}>
          Run QA again
        </Button>
      )}
      {error && <span className="text-destructive">{error}</span>}
    </div>
  );
}

/** Approve, or reject with a required note, a ticket awaiting approval (REQ-78, REQ-79). */
export function ApprovalActions(target: Target & Labels) {
  const [note, setNote] = useState("");
  const decide = useDecision(target, note);
  return (
    <div className="flex flex-col gap-2">
      <NoteField note={note} onChange={setNote} />
      <DecisionButtons
        approve={target.approve}
        reject={target.reject}
        rerunQa={target.rerunQa}
        busy={decide.isPending}
        canReject={note.trim() !== ""}
        error={decide.isError ? decide.error.message : null}
        onDecide={(action) => decide.mutate(action)}
      />
    </div>
  );
}
