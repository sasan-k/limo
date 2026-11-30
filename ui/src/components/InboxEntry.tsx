import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Play } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import type { InboxItem } from "@/api/types";
import { ApprovalPanel } from "@/components/ApprovalPanel";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";

function useContinue(item: InboxItem, response: string, needsResponse: boolean) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      postJson(`/api/inbox/${encodeURIComponent(item.id)}/continue`, needsResponse ? { response } : {}),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["inbox"] });
      void queryClient.invalidateQueries({ queryKey: ["board"] });
      void queryClient.invalidateQueries({ queryKey: ["requirements"] });
    },
  });
}

/** Continue for one item: escalations and spec questions need a typed response, budget holds do not. */
function ContinueForm({ item }: { item: InboxItem }) {
  const [response, setResponse] = useState("");
  const needsResponse = item.kind !== "budget";
  const label = item.kind === "question" ? "Answer" : "Response";
  const send = useContinue(item, response, needsResponse);
  return (
    <>
      {needsResponse && (
        <label className="flex flex-col gap-1.5 font-medium">
          {label}
          <Textarea
            className="min-h-24"
            value={response}
            maxLength={2000}
            onChange={(e) => setResponse(e.target.value)}
          />
        </label>
      )}
      <div className="flex items-center gap-3">
        <Button
          size="sm"
          disabled={send.isPending || (needsResponse && response.trim() === "")}
          onClick={() => send.mutate()}
        >
          <Play aria-hidden />
          Continue
        </Button>
        {send.isError && <span className="text-tone-danger-fg">{send.error.message}</span>}
      </div>
    </>
  );
}

/** One inbox item: what waits (ticket, or a spec question of a requirement), the ask, and Continue — or, awaiting
 * approval, Approve/Reject (REQ-41, REQ-77). */
export function InboxEntry({ item }: { item: InboxItem }) {
  const subject = item.kind === "question" ? `${item.question} of ${item.requirement}` : item.ticket;
  return (
    <Card data-testid={`inbox-${item.ticket ?? item.question}`}>
      <CardHeader>
        <div className="flex flex-col gap-1">
          <CardTitle className="font-mono text-sm">{subject}</CardTitle>
          <CardDescription>{item.project}</CardDescription>
        </div>
        <StatusBadge kind="inbox" status={item.kind} />
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        <p>{item.reason}</p>
        {item.detail && <p className="text-muted-foreground">{item.detail}</p>}
        {item.link && (
          <a
            className="text-accent inline-flex w-fit items-center gap-1 font-medium underline-offset-4 hover:underline"
            href={item.link}
            target="_blank"
            rel="noreferrer"
          >
            <ExternalLink aria-hidden className="size-4" />
            Open issue
          </a>
        )}
        {item.kind === "approval" && item.ticket && item.stage && item.run_id ? (
          <ApprovalPanel project={item.project} ticket={item.ticket} stage={item.stage} runId={item.run_id} />
        ) : (
          <ContinueForm item={item} />
        )}
      </CardContent>
    </Card>
  );
}
