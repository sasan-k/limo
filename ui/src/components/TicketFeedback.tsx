import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Send } from "lucide-react";
import { useState } from "react";

import { getJson, postJson } from "@/api/client";
import type { components } from "@/api/schema";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

type StepResult = components["schemas"]["StepResult"];

/** Feedback typed in Limo for a ticket with an open MR (conflicts, a red pipeline, comments Limo missed): Build
 * fixes it on the same MR and asks the reviewers again, as for MR comments; an escalation of the ticket closes.
 * The engine adds the files that conflict with the default branch. While a run of the ticket is under way the
 * feedback is held and sent once that run ends; the held notes are listed. */
export function TicketFeedback({ project, id }: { project: string; id: string }) {
  const queryClient = useQueryClient();
  const [text, setText] = useState("");
  const path = `/api/projects/${encodeURIComponent(project)}/tickets/${encodeURIComponent(id)}/review`;
  const held = useHeldNotes(project, id, path);
  const send = useMutation({
    mutationFn: () => postJson<StepResult>(path, { text }),
    onSuccess: () => {
      setText("");
      void queryClient.invalidateQueries({ queryKey: ["board", project] });
      void queryClient.invalidateQueries({ queryKey: ["queued-review", project, id] });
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
        {send.isSuccess && <SentNote queued={send.data.reason === "queued"} />}
        {send.isError && <span className="text-tone-danger-fg text-xs">{send.error.message}</span>}
      </div>
      <HeldNotes notes={held} />
    </div>
  );
}

/** The feedback held until the ticket's run under way finishes. */
function HeldNotes({ notes }: { notes: string[] }) {
  if (notes.length === 0) return null;
  return (
    <div className="flex flex-col gap-1">
      <span className="text-muted-foreground flex items-center gap-1.5 text-xs font-medium">
        <Clock aria-hidden className="size-3.5" />
        Queued for Build, sent once the run under way finishes
      </span>
      {notes.map((note, i) => (
        <p key={i} className="bg-muted rounded-md px-3 py-2 text-sm whitespace-pre-wrap">
          {note}
        </p>
      ))}
    </div>
  );
}

function useHeldNotes(project: string, id: string, path: string): string[] {
  const held = useQuery({
    queryKey: ["queued-review", project, id],
    queryFn: () => getJson<string[]>(path),
    refetchInterval: 5000,
  });
  return Array.isArray(held.data) ? held.data : [];
}

function SentNote({ queued }: { queued: boolean }) {
  return (
    <span className="text-muted-foreground text-xs">
      {queued ? "Queued: Build gets it once the run under way finishes." : "Sent: Build fixes it on this MR."}
    </span>
  );
}
