import type { TicketDetail } from "@/api/types";
import { Fold } from "@/components/Fold";
import { RichText } from "@/components/RichText";
import { MrChip } from "@/components/TicketChips";
import { Brief, DocBody, Facts } from "@/components/TicketDocs";
import { TicketMergeLog } from "@/components/TicketMergeLog";
import type { Step } from "@/lib/steps";

type Props = { project: string; detail: TicketDetail };

/** Ticketed opened: its facts and what it changes, then its spec and scenarios to dig into. */
export function TicketedBody({ project, detail }: Props) {
  const id = detail.ticket.id;
  const count = detail.ticket.scenarios.length;
  return (
    <>
      <Facts project={project} detail={detail} />
      <Brief brief={detail.brief} />
      <Fold label="spec" title="Spec" lazy>
        <DocBody project={project} id={id} pick="spec" />
      </Fold>
      <Fold label="scenarios" title="Scenarios" lazy note={count ? String(count) : undefined}>
        <DocBody project={project} id={id} pick="scenarios" />
      </Fold>
    </>
  );
}

/** The MR's checks after this step, up to the next one, newest first. */
function StepLog({ log, kind }: { log: TicketDetail["merge_log"]; kind: string }) {
  if (!log.length) return null;
  return (
    <section aria-label="merge-log" className="flex flex-col gap-1.5">
      <h4 className="text-xs font-semibold">On the {kind}, newest first</h4>
      <TicketMergeLog log={[...log].reverse()} />
    </section>
  );
}

/** Feedback opened: what the reviewers asked (the next fix pass answers each one), or the red pipeline or
 * conflicts Build was sent to fix, then what the MR checks did after it. */
export function FeedbackBody({
  step,
  detail,
}: {
  step: Extract<Step, { kind: "feedback" }>;
  detail: TicketDetail;
}) {
  const mr = detail.ticket.mr;
  const kind = mr?.kind.toUpperCase() ?? "MR";
  return (
    <>
      {step.sort === "comments" &&
        (step.comments ? (
          <RichText text={step.comments} className="text-sm" />
        ) : (
          <p className="text-muted-foreground text-sm">The comments are on the {kind}.</p>
        ))}
      {mr && (
        <p className="text-muted-foreground flex flex-wrap items-center gap-2 text-xs">
          On <MrChip mr={mr} />
        </p>
      )}
      <StepLog log={step.log} kind={kind} />
    </>
  );
}

/** Merged or Closed opened: the MR, and the issue it closed. */
export function EndBody({ detail }: { detail: TicketDetail }) {
  const { mr } = detail.ticket;
  return mr ? (
    <p className="flex flex-wrap items-center gap-2 text-sm">
      <MrChip mr={mr} />
    </p>
  ) : null;
}

/** One push to the MR/PR opened: the MR, what its checks did about merging until the next push, and for the
 * latest push why auto-merge was refused. */
export function MrBody({ step }: { step: Extract<Step, { kind: "mr" }>; detail: TicketDetail }) {
  const { mr } = step;
  return (
    <>
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <MrChip mr={mr} />
      </p>
      {step.latest && mr.auto_merge_error && (
        <p className="text-tone-danger-fg text-xs break-words">{mr.auto_merge_error}</p>
      )}
      <StepLog log={step.log} kind={mr.kind.toUpperCase()} />
    </>
  );
}
