import { ApprovalActions } from "@/components/ApprovalActions";
import { Proof } from "@/components/Proof";
import { RunLinks } from "@/components/RunLinks";

type Props = { project: string; ticket: string; stage: string; runId: string };

/** A held stage: the QA proof before the first MR, else which stage finished, its run log and report, and the decision (REQ-77). */
export function ApprovalPanel({ project, ticket, stage, runId }: Props) {
  if (stage === "qa")
    return (
      <div className="flex flex-col gap-4">
        <Proof project={project} ticket={ticket} />
        <ApprovalActions
          project={project}
          ticket={ticket}
          approve="Approve, open the MR"
          reject="Send back to Build"
          rerunQa
        />
      </div>
    );
  return (
    <div className="flex flex-col gap-3">
      <p>{`Finished stage: ${stage}`}</p>
      <RunLinks runId={runId} />
      <ApprovalActions project={project} ticket={ticket} />
    </div>
  );
}
