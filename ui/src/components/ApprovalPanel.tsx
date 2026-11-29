import { ApprovalActions } from "@/components/ApprovalActions";
import { RunLinks } from "@/components/RunLinks";

type Props = { project: string; feature: string; ticket: string; stage: string; runId: string };

/** A held stage: which stage finished, its run log and report, and the decision (REQ-77). */
export function ApprovalPanel({ project, feature, ticket, stage, runId }: Props) {
  return (
    <div className="flex flex-col gap-3">
      <p>{`Finished stage: ${stage}`}</p>
      <RunLinks runId={runId} />
      <ApprovalActions project={project} feature={feature} ticket={ticket} />
    </div>
  );
}
