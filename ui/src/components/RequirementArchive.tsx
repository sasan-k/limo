import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import type { ArchiveResult, RequirementDetail, RequirementTicket } from "@/api/types";
import { Notice } from "@/components/Notice";
import { Button } from "@/components/ui/button";
import { formatTime } from "@/lib/format";

function useArchiveAction(path: string, onDone: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: object) => postJson<ArchiveResult>(path, body),
    onSuccess: (result) => {
      for (const key of ["requirements", "requirement", "board", "inbox"]) {
        void queryClient.invalidateQueries({ queryKey: [key] });
      }
      if (result.errors.length === 0) onDone();
    },
  });
}

/** What the host side did: issues and MRs closed or reopened, and what failed there. */
function HostOutcome({ result, verb }: { result: ArchiveResult | undefined; verb: string }) {
  if (!result) return null;
  const done = [...result.issues.map((n) => `issue #${n}`), ...result.mrs.map((n) => `MR !${n}`)];
  return (
    <>
      {done.length > 0 && (
        <p className="text-muted-foreground text-xs">
          {verb}: {done.join(", ")}
        </p>
      )}
      {result.errors.map((e) => (
        <p key={e} className="text-tone-danger-fg text-xs">
          {e}
        </p>
      ))}
    </>
  );
}

/** Its tickets not yet done or abandoned: a count, and the list on demand. */
function OpenTickets({ tickets }: { tickets: RequirementTicket[] }) {
  const [shown, setShown] = useState(false);
  const open = tickets.filter((t) => t.status !== "done" && t.status !== "abandoned");
  if (open.length === 0) return <span className="text-muted-foreground text-sm">No open tickets.</span>;
  return (
    <div className="flex flex-col gap-1">
      <span className="flex items-center gap-2 text-sm">
        {open.length} open {open.length === 1 ? "ticket" : "tickets"}
        <Button size="sm" variant="ghost" className="h-7 px-2" onClick={() => setShown(!shown)}>
          {shown ? "Hide open tickets" : "Show open tickets"}
        </Button>
      </span>
      {shown && (
        <ul aria-label="open tickets" className="flex flex-col gap-0.5 text-sm">
          {open.map((t) => (
            <li key={t.id} className="flex gap-2">
              <span className="text-muted-foreground font-mono text-xs leading-5">{t.id}</span>
              <span className="truncate">{t.title}</span>
              <span className="text-muted-foreground text-xs leading-5">{t.status}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ArchiveAsk(props: {
  detail: RequirementDetail;
  pending: boolean;
  onArchive: (close: boolean) => void;
  onKeep: () => void;
}) {
  const [close, setClose] = useState(false);
  return (
    <div className="flex flex-col gap-2 rounded-md border border-border p-3">
      <span className="text-sm">
        Archive {props.detail.id} and its tickets? They leave the board and the runner; nothing is deleted and
        Restore brings them back.
      </span>
      <OpenTickets tickets={props.detail.tickets} />
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={close} onChange={(e) => setClose(e.target.checked)} />
        Close their open issues and MRs with a comment
      </label>
      <div className="flex gap-2">
        <Button size="sm" disabled={props.pending} onClick={() => props.onArchive(close)}>
          Yes, archive it
        </Button>
        <Button size="sm" variant="outline" onClick={props.onKeep}>
          Keep it
        </Button>
      </div>
    </div>
  );
}

/** Archive: the requirement and its tickets leave the board, the runner and the inbox; nothing is deleted.
 * Optionally its tickets' open issues and MRs are closed with a comment (reopened on restore). */
export function RequirementArchive(props: {
  detail: RequirementDetail;
  base: string;
  onArchived: () => void;
}) {
  const { detail } = props;
  const [asking, setAsking] = useState(false);
  const archive = useArchiveAction(`${props.base}/archive`, props.onArchived);
  if (detail.archived_at) return null;
  if (detail.archive_blocker) {
    return (
      <section aria-label="archive requirement" className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="ghost" className="w-fit" disabled>
          <Archive aria-hidden />
          Archive requirement
        </Button>
        <span className="text-muted-foreground text-xs">Not now: {detail.archive_blocker}.</span>
      </section>
    );
  }
  return (
    <section aria-label="archive requirement" className="flex flex-col gap-2">
      {asking ? (
        <ArchiveAsk
          detail={detail}
          pending={archive.isPending}
          onArchive={(close) => archive.mutate({ close_on_host: close })}
          onKeep={() => setAsking(false)}
        />
      ) : (
        <Button size="sm" variant="ghost" className="w-fit" onClick={() => setAsking(true)}>
          <Archive aria-hidden />
          Archive requirement
        </Button>
      )}
      <HostOutcome result={archive.data} verb="Closed" />
      {archive.error && <span className="text-tone-danger-fg text-sm">{archive.error.message}</span>}
    </section>
  );
}

/** An archived requirement: when it was archived, and Restore. */
export function ArchivedNotice(props: { detail: RequirementDetail; base: string; onRestored: () => void }) {
  const restore = useArchiveAction(`${props.base}/restore`, props.onRestored);
  if (!props.detail.archived_at) return null;
  return (
    <Notice
      tone="neutral"
      icon={Archive}
      action={
        <Button size="sm" variant="outline" disabled={restore.isPending} onClick={() => restore.mutate({})}>
          <ArchiveRestore aria-hidden />
          Restore
        </Button>
      }
    >
      <p>
        Archived {formatTime(props.detail.archived_at)}. It and its tickets are off the board and the runner
        until restored.
      </p>
      <HostOutcome result={restore.data} verb="Reopened" />
      {restore.error && <span className="text-tone-danger-fg text-sm">{restore.error.message}</span>}
    </Notice>
  );
}
