import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, ExternalLink, Play, RotateCcw } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import type { InboxItem } from "@/api/types";
import { ApprovalPanel } from "@/components/ApprovalPanel";
import { EscalationDetails } from "@/components/EscalationDetails";
import { RaiseBudget } from "@/components/RaiseBudget";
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

/** Continue for one item: escalations and spec questions need a typed response, budget holds and review
 * to-dos (Done) do not. */
function ContinueForm({ item }: { item: InboxItem }) {
  const [response, setResponse] = useState("");
  const needsResponse = item.kind !== "budget" && item.kind !== "todo";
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
          {item.kind === "todo" ? <Check aria-hidden /> : <Play aria-hidden />}
          {item.kind === "todo" ? "Done" : "Continue"}
        </Button>
        {send.isError && <span className="text-tone-danger-fg">{send.error.message}</span>}
      </div>
    </>
  );
}

type Stage = NonNullable<InboxItem["stage"]>;

function useRetry(item: InboxItem) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (stage: Stage) => postJson(`/api/inbox/${encodeURIComponent(item.id)}/retry`, { stage }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["inbox"] });
      void queryClient.invalidateQueries({ queryKey: ["board"] });
    },
  });
}

/** Retry <stage> on an escalation: the ticket runs the stage that failed again, with no resolver run (for
 * setup errors such as an unsupported model). */
function RetryStage({ item, stage }: { item: InboxItem; stage: Stage }) {
  const retry = useRetry(item);
  return (
    <div className="flex items-center gap-3">
      <Button size="sm" variant="outline" disabled={retry.isPending} onClick={() => retry.mutate(stage)}>
        <RotateCcw aria-hidden />
        Retry {stage}
      </Button>
      <span className="text-muted-foreground text-xs">Runs {stage} again without the resolver.</span>
      {retry.isError && <span className="text-tone-danger-fg">{retry.error.message}</span>}
    </div>
  );
}

const CHOICE: Partial<Record<Stage, { label: string; icon: typeof Play }>> = {
  plan: { label: "Re-plan", icon: RotateCcw },
  build: { label: "Retry build", icon: Play },
  close: { label: "Accept as is", icon: Check },
};

/** Verify sent the ticket back, or the resolver suggests a re-plan: the human picks what happens next (or
 * types a reply above for the resolver); nothing runs until then. */
function Choices({ item, stages }: { item: InboxItem; stages: Stage[] }) {
  const retry = useRetry(item);
  return (
    <div className="flex flex-wrap items-center gap-2">
      {stages.map((stage) => {
        const look = CHOICE[stage] ?? { label: `Retry ${stage}`, icon: RotateCcw };
        const Icon = look.icon;
        return (
          <Button
            key={stage}
            size="sm"
            variant={stage === "close" ? "default" : "outline"}
            disabled={retry.isPending}
            onClick={() => retry.mutate(stage)}
          >
            <Icon aria-hidden />
            {look.label}
          </Button>
        );
      })}
      {retry.isError && <span className="text-tone-danger-fg">{retry.error.message}</span>}
    </div>
  );
}

/** An escalation in two plain parts, what is wrong and what the person does; any other item as it is. */
function Message({ item }: { item: InboxItem }) {
  if (item.kind !== "escalation" || !item.detail)
    return (
      <>
        <p>{item.reason}</p>
        {item.detail && <p className="text-muted-foreground whitespace-pre-line">{item.detail}</p>}
      </>
    );
  return (
    <dl className="flex flex-col gap-3 text-base">
      <div className="flex flex-col gap-1">
        <dt className="text-muted-foreground text-xs font-medium uppercase">What's wrong</dt>
        <dd className="whitespace-pre-line">{item.detail}</dd>
      </div>
      <div className="flex flex-col gap-1">
        <dt className="text-muted-foreground text-xs font-medium uppercase">What you do</dt>
        <dd className="font-medium whitespace-pre-line">{item.reason}</dd>
      </div>
    </dl>
  );
}

/** What an item is about: a ticket, a spec question of a requirement, or a review to-do's repo. */
function subjectOf(item: InboxItem): string | null | undefined {
  if (item.kind === "question") return `${item.question} of ${item.requirement}`;
  if (item.kind === "todo") return `${item.subject} · ${item.repo}`;
  return item.ticket;
}

/** What the human can do: approve/reject a held stage, or continue (and, on an escalation, retry its stage). */
function Actions({ item }: { item: InboxItem }) {
  if (item.kind === "approval" && item.ticket && item.stage && item.run_id)
    return (
      <ApprovalPanel project={item.project} ticket={item.ticket} stage={item.stage} runId={item.run_id} />
    );
  const choices = item.choices ?? [];
  if (choices.length > 1)
    return (
      <>
        <ContinueForm item={item} />
        <Choices item={item} stages={choices} />
      </>
    );
  return (
    <>
      {item.kind === "budget" && <RaiseBudget item={item} />}
      <ContinueForm item={item} />
      {item.kind === "escalation" && choices[0] && <RetryStage item={item} stage={choices[0]} />}
    </>
  );
}

/** One inbox item: what waits (ticket, or a spec question of a requirement), the ask, and Continue — or, awaiting
 * approval, Approve/Reject (REQ-41, REQ-77). */
export function InboxEntry({ item }: { item: InboxItem }) {
  const subject = subjectOf(item);
  const linkLabel = item.kind === "todo" ? "Open MR" : "Open issue";
  return (
    <Card data-testid={`inbox-${item.ticket ?? item.question ?? item.id}`}>
      <CardHeader>
        <div className="flex flex-col gap-1">
          <CardTitle className="font-mono text-sm">{subject}</CardTitle>
          <CardDescription>{item.project}</CardDescription>
        </div>
        <StatusBadge kind="inbox" status={item.kind} />
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        <Message item={item} />
        {item.link && (
          <a
            className="text-accent inline-flex w-fit items-center gap-1 font-medium underline-offset-4 hover:underline"
            href={item.link}
            target="_blank"
            rel="noreferrer"
          >
            <ExternalLink aria-hidden className="size-4" />
            {linkLabel}
          </a>
        )}
        <EscalationDetails item={item} />
        <Actions item={item} />
      </CardContent>
    </Card>
  );
}
