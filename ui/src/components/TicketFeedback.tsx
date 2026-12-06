import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Send } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

/** Review feedback typed in Limo, for when Limo misses the MR's comments: Build fixes it on the same MR and
 * asks the reviewers again, as for MR comments. Only while the ticket is in review. */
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
        Review feedback for Build
        <Textarea
          className="min-h-20"
          value={text}
          maxLength={8000}
          placeholder="What the reviewer asked for, if Limo did not pick it up from the MR"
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
