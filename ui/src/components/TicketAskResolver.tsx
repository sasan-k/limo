import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LifeBuoy } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

function useAsk(project: string, id: string, done: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (text: string) =>
      postJson(`/api/projects/${encodeURIComponent(project)}/tickets/${encodeURIComponent(id)}/resolver`, {
        text,
      }),
    onSuccess: () => {
      done();
      void queryClient.invalidateQueries({ queryKey: ["board", project] });
      void queryClient.invalidateQueries({ queryKey: ["inbox"] });
    },
  });
}

/** Ask the resolver about a ticket, any time: a resolver run with the request as human input picks the action
 * (retry a stage, a fix pass on the MR, re-plan, answer, retitle) or asks back in the Inbox. The ticket's open
 * escalation closes. */
export function TicketAskResolver({ project, id, status }: { project: string; id: string; status: string }) {
  const [text, setText] = useState("");
  const ask = useAsk(project, id, () => setText(""));
  if (status === "done" || status === "abandoned") return null;
  return (
    <div className="flex flex-col gap-2">
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        Ask the resolver
        <Textarea
          className="min-h-20"
          value={text}
          maxLength={8000}
          placeholder="e.g. the reviewer says there are conflicts, fix them · re-plan with … · retry verify"
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <div className="flex items-center gap-3">
        <Button
          size="sm"
          variant="outline"
          disabled={ask.isPending || text.trim() === ""}
          onClick={() => ask.mutate(text)}
        >
          <LifeBuoy aria-hidden />
          Ask the resolver
        </Button>
        {ask.isSuccess && (
          <span className="text-muted-foreground text-xs">
            Sent: the resolver acts on it or asks you in the Inbox.
          </span>
        )}
        {ask.isError && <span className="text-tone-danger-fg text-xs">{ask.error.message}</span>}
      </div>
    </div>
  );
}
