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

/** A review round opened: what the reviewers asked; the pass after it fixed them and answered. */
export function ReviewBody({
  step,
  detail,
}: {
  step: Extract<Step, { kind: "review" }>;
  detail: TicketDetail;
}) {
  const mr = detail.ticket.mr;
  return (
    <>
      {step.comments ? (
        <RichText text={step.comments} className="text-sm" />
      ) : (
        <p className="text-muted-foreground text-sm">The comments are on the MR.</p>
      )}
      <p className="text-muted-foreground flex flex-wrap items-center gap-2 text-xs">
        The next step fixed them and answered each one on {mr ? <MrChip mr={mr} /> : "the MR"}
      </p>
    </>
  );
}

/** The MR/PR opened: its state, why auto-merge was refused, and what each check did about merging. */
export function MrBody({ step, detail }: { step: Extract<Step, { kind: "mr" }>; detail: TicketDetail }) {
  const { mr } = step;
  return (
    <>
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <MrChip mr={mr} />
      </p>
      {mr.auto_merge_error && (
        <p className="text-tone-danger-fg text-xs break-words">{mr.auto_merge_error}</p>
      )}
      {detail.merge_log.length > 0 && (
        <Fold label="merge-log" title="Merge log" note={String(detail.merge_log.length)}>
          <TicketMergeLog log={detail.merge_log} />
        </Fold>
      )}
    </>
  );
}
