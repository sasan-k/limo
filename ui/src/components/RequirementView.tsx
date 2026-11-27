import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { deleteResource, getJson, postJson, putJson } from "@/api/client";
import type { RequirementDetail } from "@/api/types";
import { SpecRunLog } from "@/components/SpecRunLog";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";

function useRequirementActions(base: string, onDeleted: () => void) {
  const queryClient = useQueryClient();
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["requirements"] });
    void queryClient.invalidateQueries({ queryKey: ["requirement"] });
  };
  return {
    spec: useMutation({ mutationFn: () => postJson(`${base}/spec`, {}), onSuccess: refresh }),
    save: useMutation({ mutationFn: (body: string) => putJson(base, { body }), onSuccess: refresh }),
    remove: useMutation({
      mutationFn: () => deleteResource(base),
      onSuccess: () => {
        refresh();
        onDeleted();
      },
    }),
  };
}

type Actions = ReturnType<typeof useRequirementActions>;

function EditBox(props: { draft: string; setDraft: (d: string | null) => void; actions: Actions }) {
  const { draft, setDraft, actions } = props;
  return (
    <>
      <label className="flex flex-col gap-1 text-sm">
        Request
        <textarea
          className="min-h-40 rounded-md border border-border bg-background p-2"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
      </label>
      <div className="flex gap-2">
        <Button
          size="sm"
          disabled={draft.trim() === "" || actions.save.isPending}
          onClick={() => actions.save.mutate(draft, { onSuccess: () => setDraft(null) })}
        >
          Save
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setDraft(null)}>
          Cancel
        </Button>
      </div>
    </>
  );
}

function ActionBar(props: { detail: RequirementDetail; actions: Actions; onEdit: () => void }) {
  const { detail, actions } = props;
  const editable = detail.status === "new";
  const startable = editable || detail.status === "failed";
  const error = actions.spec.error ?? actions.save.error ?? actions.remove.error;
  return (
    <div className="flex flex-wrap items-center gap-2">
      {startable && (
        <Button size="sm" disabled={actions.spec.isPending} onClick={() => actions.spec.mutate()}>
          {editable ? "Create tickets" : "Retry create tickets"}
        </Button>
      )}
      {editable && (
        <>
          <Button size="sm" variant="outline" onClick={props.onEdit}>
            Edit
          </Button>
          <Button size="sm" variant="ghost" onClick={() => actions.remove.mutate()}>
            Delete
          </Button>
        </>
      )}
      {error && <span className="text-destructive text-sm">{error.message}</span>}
    </div>
  );
}

function RequestBody(props: { detail: RequirementDetail; base: string; onDeleted: () => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const actions = useRequirementActions(props.base, props.onDeleted);
  if (draft !== null) {
    return (
      <div className="flex flex-col gap-3">
        <EditBox draft={draft} setDraft={setDraft} actions={actions} />
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-3">
      <pre className="max-h-96 overflow-auto rounded-md bg-muted p-3 text-sm whitespace-pre-wrap">
        {props.detail.body}
      </pre>
      <ActionBar detail={props.detail} actions={actions} onEdit={() => setDraft(props.detail.body)} />
    </div>
  );
}

function SpecFiles({ detail }: { detail: RequirementDetail }) {
  if (detail.files.length === 0) return null;
  return (
    <section aria-label="spec files" className="flex flex-col gap-2">
      <h3 className="font-medium">Files</h3>
      {detail.files.map((f) => (
        <details key={f.path} className="rounded-md border border-border p-2">
          <summary className="cursor-pointer font-mono text-sm">{f.path}</summary>
          <pre className="mt-2 max-h-96 overflow-auto text-xs whitespace-pre-wrap">{f.content}</pre>
        </details>
      ))}
    </section>
  );
}

function SpecRuns({ detail }: { detail: RequirementDetail }) {
  if (detail.runs.length === 0) return null;
  return (
    <section aria-label="spec runs" className="flex flex-col gap-2">
      <h3 className="font-medium">Spec runs</h3>
      {detail.runs.map((spec) => (
        <SpecRunLog key={spec.run.id} spec={spec} />
      ))}
    </section>
  );
}

/** One requirement document: its request, the files spec wrote, and what each spec run loaded. */
export function RequirementView(props: { project: string; id: string; onDeleted: () => void }) {
  const base = `/api/projects/${encodeURIComponent(props.project)}/requirements/${props.id}`;
  const detail = useQuery({
    queryKey: ["requirement", props.project, props.id],
    queryFn: () => getJson<RequirementDetail>(base),
  });
  if (detail.isPending) return <p className="text-muted-foreground">Loading {props.id}…</p>;
  if (detail.isError) return <p className="text-destructive">{detail.error.message}</p>;
  const d = detail.data;
  return (
    <article aria-label={`requirement ${d.id}`} className="flex flex-col gap-4">
      <header className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">
          {d.id} — {d.title}
        </h2>
        <StatusBadge status={d.status} />
      </header>
      {d.status === "questions" && (
        <p className="text-sm">Spec is waiting for answers to its questions in the Inbox.</p>
      )}
      {d.error && <p className="text-destructive text-sm">{d.error}</p>}
      <RequestBody detail={d} base={base} onDeleted={props.onDeleted} />
      <SpecFiles detail={d} />
      <SpecRuns detail={d} />
    </article>
  );
}
