import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CircleDot,
  ExternalLink,
  FileText,
  GitBranch,
  GitPullRequest,
  MessageCircleQuestion,
  Pencil,
  Play,
  RotateCcw,
  Trash2,
} from "lucide-react";
import { useState } from "react";

import { deleteResource, getJson, postJson, putJson } from "@/api/client";
import type { RequirementDetail } from "@/api/types";
import { ErrorNote, Loading, Notice } from "@/components/Notice";
import {
  RequirementGuide,
  RequirementSummary,
  GUIDE_FILE,
  SUMMARY_FILE,
} from "@/components/RequirementGuide";
import { IssueChange } from "@/components/IssueChange";
import { ArchivedNotice, RequirementArchive } from "@/components/RequirementArchive";
import { RequirementCancel } from "@/components/RequirementCancel";
import { RequirementTickets } from "@/components/RequirementTickets";
import { FEEDBACK_FILE, RequirementRevise } from "@/components/RequirementRevise";
import { ReviewBar } from "@/components/ReviewBar";
import { RichText } from "@/components/RichText";
import { SpecRunLog } from "@/components/SpecRunLog";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { RequestEditor, RequestImages, usePastedImages, type RequestDraft } from "@/components/RequestEditor";

function useRequirementActions(base: string, onDeleted: () => void) {
  const queryClient = useQueryClient();
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["requirements"] });
    void queryClient.invalidateQueries({ queryKey: ["requirement"] });
  };
  return {
    spec: useMutation({ mutationFn: () => postJson(`${base}/spec`, {}), onSuccess: refresh }),
    push: useMutation({ mutationFn: () => postJson(`${base}/push`, {}), onSuccess: refresh }),
    createMr: useMutation({ mutationFn: () => postJson(`${base}/mr`, {}), onSuccess: refresh }),
    save: useMutation({
      mutationFn: (draft: RequestDraft) => putJson(base, draft),
      onSuccess: refresh,
    }),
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

const imageUrl = (base: string) => (name: string) => `${base}/images/${encodeURIComponent(name)}`;

function EditBox(props: {
  draft: string;
  setDraft: (d: string | null) => void;
  actions: Actions;
  base: string;
}) {
  const { draft, setDraft, actions } = props;
  const images = usePastedImages();
  return (
    <>
      <RequestEditor
        label="Request"
        value={draft}
        onChange={setDraft}
        images={images}
        savedUrl={imageUrl(props.base)}
      />
      <div className="flex gap-2">
        <Button
          size="sm"
          disabled={draft.trim() === "" || actions.save.isPending}
          onClick={() => actions.save.mutate(images.payload(draft), { onSuccess: () => setDraft(null) })}
        >
          Save
        </Button>
        <Button size="sm" variant="outline" onClick={() => setDraft(null)}>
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
          {editable ? <Play aria-hidden /> : <RotateCcw aria-hidden />}
          {editable ? "Create tickets" : "Retry create tickets"}
        </Button>
      )}
      {editable && (
        <>
          <Button size="sm" variant="outline" onClick={props.onEdit}>
            <Pencil aria-hidden />
            Edit
          </Button>
          <Button size="sm" variant="ghost" onClick={() => actions.remove.mutate()}>
            <Trash2 aria-hidden />
            Delete
          </Button>
        </>
      )}
      {error && <span className="text-tone-danger-fg text-sm">{error.message}</span>}
    </div>
  );
}

function RequirementReview(props: { detail: RequirementDetail; actions: Actions }) {
  const { detail, actions } = props;
  const waiting =
    detail.status === "ticketed" ? "Its tickets are planned once this MR is merged." : undefined;
  return (
    <ReviewBar
      review={detail.review ?? null}
      base="the default branch"
      push={actions.push}
      createMr={actions.createMr}
      waiting={waiting}
    />
  );
}

function RequestBody(props: { detail: RequirementDetail; base: string; onDeleted: () => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const actions = useRequirementActions(props.base, props.onDeleted);
  if (draft !== null) {
    return (
      <div className="flex flex-col gap-3">
        <EditBox draft={draft} setDraft={setDraft} actions={actions} base={props.base} />
      </div>
    );
  }
  const live = !props.detail.archived_at;
  return (
    <div className="flex flex-col gap-3">
      {live && <RequirementReview detail={props.detail} actions={actions} />}
      <RichText
        text={props.detail.body}
        className="bg-muted max-h-96 overflow-auto rounded-md p-4 font-sans text-sm leading-relaxed"
      />
      <RequestImages names={props.detail.images} url={imageUrl(props.base)} />
      {live && (
        <ActionBar detail={props.detail} actions={actions} onEdit={() => setDraft(props.detail.body)} />
      )}
    </div>
  );
}

function SpecFiles({ detail }: { detail: RequirementDetail }) {
  const shown = (path: string) =>
    ![SUMMARY_FILE, GUIDE_FILE, FEEDBACK_FILE].includes(path) && !path.startsWith("history/");
  const files = detail.files.filter((f) => shown(f.path));
  if (files.length === 0) return null;
  return (
    <section aria-label="spec files" className="flex flex-col gap-2">
      <h3 className="text-hue-4-fg text-sm font-semibold">Files</h3>
      {files.map((f) => (
        <details key={f.path} className="group rounded-md border border-border">
          <summary className="hover:bg-muted flex cursor-pointer items-center gap-2 rounded-md px-3 py-2 text-sm">
            <FileText aria-hidden className="text-muted-foreground size-4" />
            <span className="font-mono text-xs">{f.path}</span>
          </summary>
          <RichText
            text={f.content}
            className="max-h-96 overflow-auto border-t border-border px-3 py-2 text-xs"
          />
        </details>
      ))}
    </section>
  );
}

function SpecRuns({ detail }: { detail: RequirementDetail }) {
  if (detail.runs.length === 0) return null;
  return (
    <section aria-label="spec runs" className="flex flex-col gap-2">
      <h3 className="text-hue-4-fg text-sm font-semibold">Runs</h3>
      {detail.runs.map((spec) => (
        <SpecRunLog key={spec.run.id} spec={spec} />
      ))}
    </section>
  );
}

/** The host issue the document was imported from, opened in a new tab. */
function SourceIssue({ source }: { source: NonNullable<RequirementDetail["source"]> }) {
  const link = "text-muted-foreground flex w-fit items-center gap-1 text-xs font-medium hover:underline";
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <a href={source.url} target="_blank" rel="noopener noreferrer" className={link}>
        <CircleDot aria-hidden className="size-3.5" />
        Imported from issue #{source.number}
        <ExternalLink aria-hidden className="size-3" />
      </a>
      {source.branch && (
        <span className="text-muted-foreground flex items-center gap-1 text-xs font-medium">
          <GitBranch aria-hidden className="size-3.5" />
          continues <span className="font-mono">{source.branch}</span>
        </span>
      )}
      {source.pr && source.pr_url ? (
        <a href={source.pr_url} target="_blank" rel="noopener noreferrer" className={link}>
          <GitPullRequest aria-hidden className="size-3.5" />
          MR/PR #{source.pr}
          <ExternalLink aria-hidden className="size-3" />
        </a>
      ) : null}
    </div>
  );
}

/** Questions waiting, a failed spec, and a change of its imported issue. */
function Notes({ detail, base }: { detail: RequirementDetail; base: string }) {
  return (
    <>
      {detail.status === "questions" && (
        <Notice tone="warning" icon={MessageCircleQuestion}>
          <p>Spec is waiting for answers to its questions in the Inbox.</p>
        </Notice>
      )}
      {detail.error && <ErrorNote message={detail.error} />}
      {!detail.archived_at && <IssueChange detail={detail} base={base} />}
    </>
  );
}

/** Revise and Cancel: only while it is not archived. */
function LiveActions(props: { detail: RequirementDetail; base: string; onDeleted: () => void }) {
  const { detail, base } = props;
  if (detail.archived_at) return null;
  return (
    <>
      <RequirementRevise detail={detail} base={base} />
      <RequirementCancel detail={detail} base={base} onCancelled={props.onDeleted} />
    </>
  );
}

/** One requirement document: its request, the files spec wrote, and what each spec run loaded. */
export function RequirementView(props: {
  project: string;
  id: string;
  onDeleted: () => void;
  onArchived?: () => void;
  onRestored?: () => void;
}) {
  const base = `/api/projects/${encodeURIComponent(props.project)}/requirements/${props.id}`;
  const detail = useQuery({
    queryKey: ["requirement", props.project, props.id],
    queryFn: () => getJson<RequirementDetail>(base),
  });
  if (detail.isPending) return <Loading label={`Loading ${props.id}`} />;
  if (detail.isError)
    return <ErrorNote message={detail.error.message} onRetry={() => void detail.refetch()} />;
  const d = detail.data;
  return (
    <article aria-label={`requirement ${d.id}`} className="flex max-w-3xl flex-col gap-5">
      <header className="flex flex-col gap-1.5">
        <div className="flex items-center gap-2">
          <span className="text-muted-foreground font-mono text-xs">{d.id}</span>
          <StatusBadge kind="requirement" status={d.status} />
        </div>
        <h2 className="text-lg font-semibold">{d.title}</h2>
        {d.source && <SourceIssue source={d.source} />}
      </header>
      <ArchivedNotice detail={d} base={base} onRestored={props.onRestored ?? (() => undefined)} />
      <RequirementArchive detail={d} base={base} onArchived={props.onArchived ?? props.onDeleted} />
      <Notes detail={d} base={base} />
      <RequirementSummary detail={d} />
      <RequirementGuide detail={d} base={base} />
      <RequestBody detail={d} base={base} onDeleted={props.onDeleted} />
      <LiveActions detail={d} base={base} onDeleted={props.onDeleted} />
      <RequirementTickets detail={d} project={props.project} />
      <SpecFiles detail={d} />
      <SpecRuns detail={d} />
    </article>
  );
}
