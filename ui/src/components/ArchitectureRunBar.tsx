import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FolderSearch, Lock, RefreshCw, Sparkles, Upload } from "lucide-react";
import { useState } from "react";

import { useArchitectureUrl } from "@/api/architecture";
import { postJson } from "@/api/client";
import type { ArchitectureOverview } from "@/api/types";
import { Notice } from "@/components/Notice";
import { ReviewBar } from "@/components/ReviewBar";
import { type ArchitectureRunBody, ReviewFeedback } from "@/components/ReviewFeedback";
import { ReviewTodos } from "@/components/ReviewTodos";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

function useArchitectureActions(project: string) {
  const queryClient = useQueryClient();
  const { url } = useArchitectureUrl(project);
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["architecture"] });
  return {
    run: useMutation({
      mutationFn: (body: ArchitectureRunBody) => postJson(url("runs"), body),
      onSuccess: refresh,
    }),
    push: useMutation({
      mutationFn: () => postJson(url("push"), {}),
      onSuccess: refresh,
    }),
    createMr: useMutation({
      mutationFn: () => postJson(url("mr"), {}),
      onSuccess: refresh,
    }),
  };
}

type Actions = ReturnType<typeof useArchitectureActions>;

function StackForm(props: { actions: Actions; onDone: () => void }) {
  const [stack, setStack] = useState("");
  const start = () =>
    props.actions.run.mutate(
      { mode: "init-new", stack: stack.trim() || undefined },
      { onSuccess: props.onDone },
    );
  return (
    <div className="flex w-full flex-col gap-2 rounded-md border border-border p-3">
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        Chosen stack (leave empty if the requirements name it)
        <Textarea
          maxLength={500}
          value={stack}
          placeholder="e.g. Python FastAPI, React, PostgreSQL"
          onChange={(e) => setStack(e.target.value)}
        />
      </label>
      <div className="flex gap-2">
        <Button size="sm" disabled={props.actions.run.isPending} onClick={start}>
          Start init new
        </Button>
        <Button size="sm" variant="outline" onClick={props.onDone}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

function Blockers(props: { overview: ArchitectureOverview; actions: Actions }) {
  const { overview, actions } = props;
  const push = (
    <Button
      size="sm"
      variant="outline"
      disabled={actions.push.isPending}
      onClick={() => actions.push.mutate()}
    >
      <Upload aria-hidden />
      Push again
    </Button>
  );
  return (
    <>
      <ReviewBar
        review={overview.review}
        base={overview.base}
        push={actions.push}
        createMr={actions.createMr}
        waiting={`Plan and the other agents read ${overview.base}'s context/ until it is merged.`}
      />
      {overview.unpushed > 0 && !overview.review?.error && (
        <Notice tone="warning" icon={Upload} action={push}>
          <p>
            {overview.unpushed} context commit(s) on {overview.branch} are not pushed yet.
          </p>
        </Notice>
      )}
      {overview.blocked && overview.unpushed === 0 && (
        <Notice tone="info" icon={Lock}>
          <p>Architecture can't start now: {overview.blocked}.</p>
        </Notice>
      )}
    </>
  );
}

/** The three architecture runs. Their context/ changes go to the repo's open architecture branch, never
 * straight to the default branch; Create MR sends that branch for review. */
export function ArchitectureRunBar(props: { project: string; overview: ArchitectureOverview }) {
  const actions = useArchitectureActions(props.project);
  const [askStack, setAskStack] = useState(false);
  const disabled = props.overview.blocked !== null || actions.run.isPending;
  const error = actions.run.error ?? actions.push.error;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={disabled} onClick={() => actions.run.mutate({ mode: "init-existing" })}>
          <FolderSearch aria-hidden />
          Init existing
        </Button>
        <Button size="sm" variant="outline" disabled={disabled} onClick={() => setAskStack(true)}>
          <Sparkles aria-hidden />
          Init new
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={disabled}
          onClick={() => actions.run.mutate({ mode: "refresh" })}
        >
          <RefreshCw aria-hidden />
          Refresh
        </Button>
        {error && <span className="text-tone-danger-fg text-sm">{error.message}</span>}
      </div>
      {askStack && props.overview.blocked === null && (
        <StackForm actions={actions} onDone={() => setAskStack(false)} />
      )}
      <Blockers overview={props.overview} actions={actions} />
      <ReviewTodos todos={props.overview.todos ?? []} />
      <ReviewFeedback overview={props.overview} revise={actions.run} />
    </div>
  );
}
