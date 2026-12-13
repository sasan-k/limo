import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { TicketDetail, TicketDocs } from "@/api/types";
import { BuildModelPicker } from "@/components/BuildModelPicker";
import { ErrorNote, Loading } from "@/components/Notice";
import { RichText } from "@/components/RichText";
import { HUE_SOFT, requirementHue } from "@/lib/hues";
import { cn } from "@/lib/utils";

function Chip({ children, className }: { children: string; className: string }) {
  return <span className={cn("rounded-md px-1.5 font-mono text-xs leading-5", className)}>{children}</span>;
}

/** Requirement in its hue, scope, dependencies and the build model. */
export function Facts({ project, detail }: { project: string; detail: TicketDetail }) {
  const { ticket } = detail;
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
      {detail.build_model && (
        <>
          <dt className="text-muted-foreground">Build model</dt>
          <dd>
            <BuildModelPicker project={project} ticket={ticket.id} value={detail.build_model} />
          </dd>
        </>
      )}
    </dl>
  );
}

function useDocs(project: string, id: string) {
  return useQuery({
    queryKey: ["board", project, "ticket", id, "docs"],
    queryFn: () =>
      getJson<TicketDocs>(
        `/api/projects/${encodeURIComponent(project)}/board/${encodeURIComponent(id)}/docs`,
      ),
  });
}

export type DocPick = "spec" | "scenarios" | "plan";

/** One of the ticket's long texts (all three fetched together, once, when the first one shows). */
export function DocBody(props: { project: string; id: string; pick: DocPick }) {
  const docs = useDocs(props.project, props.id);
  if (docs.isPending) return <Loading label="Loading" />;
  if (docs.isError) return <ErrorNote message={docs.error.message} />;
  const d = docs.data;
  if (props.pick === "spec")
    return d.spec ? (
      <RichText text={d.spec} className="bg-muted overflow-auto rounded-md p-3 text-xs" />
    ) : (
      <p className="text-muted-foreground text-sm">No spec.</p>
    );
  if (props.pick === "plan")
    return d.plan === null ? (
      <p className="text-muted-foreground text-sm">Not planned yet.</p>
    ) : (
      <RichText text={d.plan} className="bg-muted max-h-[32rem] overflow-auto rounded-md p-3 text-xs" />
    );
  if (d.scenarios.length === 0) return <p className="text-muted-foreground text-sm">None found.</p>;
  return (
    <>
      {d.scenarios.map((sc) => (
        <RichText key={sc.id} text={sc.text} className="bg-muted overflow-auto rounded-md p-3 text-xs" />
      ))}
    </>
  );
}

/** Spec's plain-words brief of what the ticket changes and what one sees after, in full. */
export function Brief({ brief }: { brief: string | null | undefined }) {
  if (!brief) return null;
  return (
    <section aria-label="what this ticket changes">
      <RichText text={brief} className="text-sm leading-relaxed" />
    </section>
  );
}
