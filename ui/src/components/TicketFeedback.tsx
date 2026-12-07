import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Send } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

/** Feedback typed in Limo for a ticket with an open MR (conflicts, a red pipeline, comments Limo missed): Build
 * fixes it on the same MR and asks the reviewers again, as for MR comments; an escalation of the ticket closes.
 * The engine adds the files that conflict with the default branch. */
export function TicketFeedback({ project, id }: { project: string; id: string }) {
  const queryClient = useQueryClient();
  const [text, setText] = useState("");
  const send = useMutation({
    mutationFn: () =>
      postJson(`/api/projects/${encodeURIComponent(project)}/tickets/${encodeURIComponent(id)}/review`, {
        text,
      }),
    onSuccess: () => {
      setText("");
      void queryClient.invalidateQueries({ queryKey: ["board", project] });
    },
  });
  return (
    <div className="flex flex-col gap-2">
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        Tell Build what to fix on this MR
        <Textarea
          className="min-h-20"
          value={text}
          maxLength={8000}
          placeholder="e.g. fix the conflicts with main, the failing pipeline, or what the reviewer asked for"
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <div className="flex items-center gap-3">
        <Button size="sm" disabled={send.isPending || text.trim() === ""} onClick={() => send.mutate()}>
          <Send aria-hidden />
          Send to Build
        </Button>
        {send.isSuccess && (
          <span className="text-muted-foreground text-xs">Sent: Build fixes it on this MR.</span>
        )}
        {send.isError && <span className="text-tone-danger-fg text-xs">{send.error.message}</span>}
      </div>
    </div>
  );
}
