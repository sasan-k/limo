import { useQuery } from "@tanstack/react-query";
import { CircleDot, ExternalLink, GitPullRequest, X } from "lucide-react";
import { useEffect, useRef } from "react";
import type { RefObject } from "react";

import { getJson } from "@/api/client";
import type { Run, TicketDetail } from "@/api/types";
import { CheckMrButton } from "@/components/CheckMrButton";
import { ErrorNote, Loading } from "@/components/Notice";
import { TicketAskResolver } from "@/components/TicketAskResolver";
import { TicketFeedback } from "@/components/TicketFeedback";
import { QueueButton } from "@/components/QueueButton";
import { StartBuildButton } from "@/components/StartBuildButton";
import { RichText } from "@/components/RichText";
import { RunActivity } from "@/components/RunActivity";
import { RunContext } from "@/components/RunContext";
import { TicketResolver } from "@/components/ResolverAuditEntry";
import { RunMeta } from "@/components/RunMeta";
import { TicketHistory } from "@/components/TicketMoves";
import { StatusBadge } from "@/components/StatusBadge";
import { TicketApproval } from "@/components/TicketApproval";
import { TicketHold } from "@/components/TicketHold";
import { TicketSpend } from "@/components/TicketSpend";
import { TicketSummary } from "@/components/TicketSummary";
import { Button } from "@/components/ui/button";
import { agentHue, HUE_SOFT, requirementHue } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";
import { Fold } from "@/components/Fold";

function Chip({ children, className }: { children: string; className: string }) {
  return <span className={cn("rounded-md px-1.5 font-mono text-xs leading-5", className)}>{children}</span>;
}

/** Requirement in its hue; tries turn warning-colored once a stage needed a retry. */
function Facts({ ticket }: { ticket: TicketDetail["ticket"] }) {
  const retried = (n: number) => (n > 1 ? "bg-tone-warning-bg text-tone-warning-fg" : "bg-muted");
  return (
    <dl className="grid grid-cols-[max-content_1fr] items-center gap-x-4 gap-y-1.5 text-sm">
      <dt className="text-muted-foreground">Requirement</dt>
      <dd>
        <Chip className={HUE_SOFT[requirementHue(ticket.requirement)]}>{ticket.requirement}</Chip>
      </dd>
      <dt className="text-muted-foreground">Scope</dt>
      <dd className="flex flex-wrap gap-1">
        {ticket.scope.length === 0
          ? "—"
          : ticket.scope.map((s) => (
              <Chip key={s} className="bg-muted">
                {s}
              </Chip>
            ))}
      </dd>
      <dt className="text-muted-foreground">Depends on</dt>
      <dd className="font-mono text-xs">{ticket.depends_on.join(", ") || "—"}</dd>
      <dt className="text-muted-foreground">Tries</dt>
      <dd className="flex gap-1">
        <Chip className={retried(ticket.plan_tries)}>{`plan ${ticket.plan_tries}`}</Chip>
        <Chip className={retried(ticket.build_tries)}>{`build ${ticket.build_tries}`}</Chip>
      </dd>
    </dl>
  );
}

/** Queue to plan a todo ticket; Check MR while its MR is open. */
function TicketActions(props: { project: string; id: string; queued: boolean; detail: TicketDetail }) {
  const { ticket } = props.detail;
  if (ticket.status === "todo")
    return <QueueButton project={props.project} id={props.id} queued={props.queued} />;
  if (ticket.status === "planned" && ticket.mr?.state !== "open")
    return <StartBuildButton project={props.project} detail={props.detail} />;
  if (ticket.mr?.state !== "open") return null;
  return (
    <>
      <CheckMrButton project={props.project} id={props.id} />
      {ticket.status !== "done" && ticket.status !== "abandoned" && (
        <TicketFeedback project={props.project} id={props.id} />
      )}
    </>
  );
}

/** The ticket's issue on the repo host, opened in a new tab. */
function IssueLink({ issue }: { issue: NonNullable<TicketDetail["ticket"]["issue"]> }) {
  return (
    <a
      href={issue.url}
      target="_blank"
      rel="noopener noreferrer"
      data-field="issue"
      className="text-muted-foreground flex items-center gap-1 text-xs font-medium hover:underline"
    >
      <CircleDot aria-hidden className="size-3.5" />
      Issue #{issue.number}
      <ExternalLink aria-hidden className="size-3" />
    </a>
  );
}

/** Its issue and PR/MR on the repo host, each when there is one. */
function HostLinks({ ticket }: { ticket: TicketDetail["ticket"] }) {
  return (
    <>
      {ticket.issue && <IssueLink issue={ticket.issue} />}
      {ticket.mr && <MrLink mr={ticket.mr} />}
    </>
  );
}

/** The ticket's PR/MR on the repo host, opened in a new tab. */
function MrLink({ mr }: { mr: NonNullable<TicketDetail["ticket"]["mr"]> }) {
  return (
    <a
      href={mr.url}
      target="_blank"
      rel="noopener noreferrer"
      data-field="mr"
      className="text-tone-progress-fg flex items-center gap-1 text-xs font-medium hover:underline"
    >
      <GitPullRequest aria-hidden className="size-3.5" />
      {mr.kind} #{mr.number} · {mr.state}
      <ExternalLink aria-hidden className="size-3" />
    </a>
  );
}

function RunRow({ run }: { run: Run }) {
  return (
    <li className="flex flex-col gap-2 rounded-md border border-border p-3 text-sm">
      <span
        className={cn(
          "flex w-fit items-center gap-1.5 rounded-md px-1.5 leading-6 font-medium capitalize",
          HUE_SOFT[agentHue(run.agent)],
        )}
      >
        <AgentIcon agent={run.agent} className="size-3.5" />
        <span>{run.agent}</span>
      </span>
      <RunMeta run={run} />
      {run.error && <ErrorNote message={run.error} />}
      {run.note && <p className="text-muted-foreground">{run.note}</p>}
      {run.output && (
        <details>
          <summary className="text-muted-foreground hover:text-foreground cursor-pointer text-xs">
            Output
          </summary>
          <RichText text={run.output} className="mt-1 max-h-64 overflow-auto text-xs" />
        </details>
      )}
      <RunContext runId={run.id} />
    </li>
  );
}

function PlanSection({ plan }: { plan: string | null }) {
  return (
    <Fold label="plan" title="Plan">
      {plan === null ? (
        <p className="text-muted-foreground text-sm">Not planned yet.</p>
      ) : (
        <RichText text={plan} className="bg-muted max-h-[32rem] overflow-auto rounded-md p-3 text-xs" />
      )}
    </Fold>
  );
}

/** What the ticket waits on: a hold or escalation, or a stage result awaiting approval. */
function Waits({ project, detail }: { project: string; detail: TicketDetail }) {
  return (
    <>
      <TicketHold project={project} ticket={detail.ticket.id} runs={detail.runs} />
      {detail.ticket.status === "awaiting_approval" && (
        <TicketApproval project={project} ticket={detail.ticket.id} />
      )}
    </>
  );
}

function Body({ project, detail }: { project: string; detail: TicketDetail }) {
  return (
    <>
      <Waits project={project} detail={detail} />
      <TicketSummary project={project} id={detail.ticket.id} />
      <Facts ticket={detail.ticket} />
      <TicketSpend runs={detail.runs} />
      <TicketHistory moves={detail.moves} />
      {detail.spec && (
        <Fold label="spec" title="Spec">
          <RichText text={detail.spec} className="bg-muted overflow-auto rounded-md p-3 text-xs" />
        </Fold>
      )}
      <Fold label="scenarios" title="Scenarios">
        {detail.scenarios.length === 0 && <p className="text-muted-foreground text-sm">None found.</p>}
        {detail.scenarios.map((sc) => (
          <RichText key={sc.id} text={sc.text} className="bg-muted overflow-auto rounded-md p-3 text-xs" />
        ))}
      </Fold>
      <PlanSection plan={detail.plan} />
      <TicketResolver project={project} ticket={detail.ticket.id} />
      <Fold label="runs" title="Runs">
        {detail.runs.length === 0 ? (
          <p className="text-muted-foreground text-sm">No runs yet.</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {detail.runs.map((run) => (
              <RunRow key={run.id} run={run} />
            ))}
          </ul>
        )}
      </Fold>
    </>
  );
}

function useEscape(onClose: () => void): void {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
}

/** Calls `onClose` on a press anywhere outside `ref` (a press on another ticket then opens that one). */
function useOutsidePress(ref: RefObject<HTMLElement | null>, onClose: () => void): void {
  useEffect(() => {
    const onDown = (e: PointerEvent) => {
      const el = ref.current;
      if (el && e.target instanceof Node && !el.contains(e.target)) onClose();
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [ref, onClose]);
}

/** One ticket's details beside the board: state, cost and tokens (total, by kind, by agent), scenarios, plan and runs. Escape, Close or a press outside it dismisses it.
 * A todo ticket gets a Queue to plan button (`queued`: it is on the runner's queue). */
export function TicketView(props: { project: string; id: string; queued: boolean; onClose: () => void }) {
  const { project, id, onClose } = props;
  const detail = useQuery({
    queryKey: ["board", project, "ticket", id],
    queryFn: () =>
      getJson<TicketDetail>(`/api/projects/${encodeURIComponent(project)}/board/${encodeURIComponent(id)}`),
  });
  useEscape(onClose);
  const panel = useRef<HTMLElement>(null);
  useOutsidePress(panel, onClose);
  const d = detail.data;
  return (
    <aside
      ref={panel}
      role="dialog"
      aria-label={`ticket ${id}`}
      className="bg-background fixed inset-y-0 right-0 z-10 flex w-full md:w-[60vw] flex-col gap-5 overflow-y-auto border-l border-border p-6 shadow-xl"
    >
      <header className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-1.5">
          <div className="flex items-center gap-2">
            <span className="text-muted-foreground font-mono text-xs">{id}</span>
            {d && <StatusBadge kind="ticket" status={d.ticket.status} field="status" />}
            {d && <HostLinks ticket={d.ticket} />}
          </div>
          {d && <h2 className="text-lg font-semibold">{d.ticket.title}</h2>}
        </div>
        <Button size="icon" variant="ghost" aria-label="Close" title="Close" onClick={onClose}>
          <X aria-hidden />
        </Button>
      </header>
      {detail.isPending && <Loading label={`Loading ${id}`} />}
      {detail.isError && <ErrorNote message={detail.error.message} />}
      {d && <TicketActions project={project} id={id} queued={props.queued} detail={d} />}
      {d && <RunActivity runs={d.runs} />}
      {d && <TicketAskResolver project={project} id={id} status={d.ticket.status} />}
      {d && <Body project={project} detail={d} />}
    </aside>
  );
}
