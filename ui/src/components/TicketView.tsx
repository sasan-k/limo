import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect } from "react";

import { getJson } from "@/api/client";
import type { Run, TicketDetail } from "@/api/types";
import { ErrorNote, Loading } from "@/components/Notice";
import { PlanNextButton } from "@/components/PlanNextButton";
import { RunMeta } from "@/components/RunMeta";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { agentHue, HUE_TEXT } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";

function Facts({ ticket }: { ticket: TicketDetail["ticket"] }) {
  const rows: Array<[string, string]> = [
    ["Requirement", ticket.requirement],
    ["Depends on", ticket.depends_on.join(", ") || "—"],
    ["Scope", ticket.scope.join(", ") || "—"],
    ["Plan tries", String(ticket.plan_tries)],
    ["Build tries", String(ticket.build_tries)],
  ];
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
      {rows.map(([term, value]) => (
        <div key={term} className="contents">
          <dt className="text-muted-foreground">{term}</dt>
          <dd className="font-mono text-xs leading-5">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function RunRow({ run }: { run: Run }) {
  return (
    <li className="flex flex-col gap-2 rounded-md border border-border p-3 text-sm">
      <span className="flex items-center gap-2 font-medium capitalize">
        <AgentIcon agent={run.agent} className={cn("size-4", HUE_TEXT[agentHue(run.agent)])} />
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
          <pre className="mt-1 max-h-64 overflow-auto text-xs whitespace-pre-wrap">{run.output}</pre>
        </details>
      )}
    </li>
  );
}

function Body({ detail }: { detail: TicketDetail }) {
  return (
    <>
      <Facts ticket={detail.ticket} />
      <section aria-label="scenarios" className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold">Scenarios</h3>
        {detail.scenarios.length === 0 && <p className="text-muted-foreground text-sm">None found.</p>}
        {detail.scenarios.map((sc) => (
          <pre key={sc.id} className="bg-muted overflow-auto rounded-md p-3 text-xs whitespace-pre-wrap">
            {sc.text}
          </pre>
        ))}
      </section>
      <section aria-label="plan" className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold">Plan</h3>
        {detail.plan === null ? (
          <p className="text-muted-foreground text-sm">Not planned yet.</p>
        ) : (
          <pre className="bg-muted max-h-[32rem] overflow-auto rounded-md p-3 text-xs whitespace-pre-wrap">
            {detail.plan}
          </pre>
        )}
      </section>
      <section aria-label="runs" className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold">Runs</h3>
        {detail.runs.length === 0 ? (
          <p className="text-muted-foreground text-sm">No runs yet.</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {detail.runs.map((run) => (
              <RunRow key={run.id} run={run} />
            ))}
          </ul>
        )}
      </section>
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

/** One ticket's details beside the board: state, scenarios, plan and runs. Escape or Close dismisses it.
 * A todo ticket gets a Plan next button (`next` is the project's picked ticket). */
export function TicketView(props: { project: string; id: string; next: string | null; onClose: () => void }) {
  const { project, id, onClose } = props;
  const detail = useQuery({
    queryKey: ["board", project, "ticket", id],
    queryFn: () =>
      getJson<TicketDetail>(`/api/projects/${encodeURIComponent(project)}/board/${encodeURIComponent(id)}`),
  });
  useEscape(onClose);
  const d = detail.data;
  return (
    <aside
      role="dialog"
      aria-label={`ticket ${id}`}
      className="bg-background fixed inset-y-0 right-0 z-10 flex w-full max-w-xl flex-col gap-5 overflow-y-auto border-l border-border p-6 shadow-xl"
    >
      <header className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-1.5">
          <div className="flex items-center gap-2">
            <span className="text-muted-foreground font-mono text-xs">{id}</span>
            {d && <StatusBadge kind="ticket" status={d.ticket.status} field="status" />}
          </div>
          {d && <h2 className="text-lg font-semibold">{d.ticket.title}</h2>}
        </div>
        <Button size="icon" variant="ghost" aria-label="Close" title="Close" onClick={onClose}>
          <X aria-hidden />
        </Button>
      </header>
      {detail.isPending && <Loading label={`Loading ${id}`} />}
      {detail.isError && <ErrorNote message={detail.error.message} />}
      {d?.ticket.status === "todo" && <PlanNextButton project={project} id={id} picked={props.next === id} />}
      {d && <Body detail={d} />}
    </aside>
  );
}
