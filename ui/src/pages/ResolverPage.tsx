import { useState } from "react";

import { useResolverAudit } from "@/api/resolver";
import { ErrorNote, Loading } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { ProjectGate } from "@/components/ProjectGate";
import { ResolverAuditList } from "@/components/ResolverAuditEntry";
import { Input } from "@/components/ui/input";
import { PAGE_ICON } from "@/lib/icons";

function ResolverBody({ project }: { project: string }) {
  const audit = useResolverAudit(project);
  const [ticket, setTicket] = useState("");
  if (audit.isPending) return <Loading label="Loading the resolver audit" />;
  if (audit.isError)
    return <ErrorNote message="Could not load the resolver audit." onRetry={() => void audit.refetch()} />;
  const needle = ticket.trim().toUpperCase();
  const entries = needle ? audit.data.filter((e) => e.ticket.toUpperCase().includes(needle)) : audit.data;
  return (
    <>
      <Input
        aria-label="Filter by ticket"
        placeholder="Filter by ticket, e.g. TKT-12"
        value={ticket}
        onChange={(e) => setTicket(e.target.value)}
        className="max-w-xs"
      />
      <ResolverAuditList entries={entries} />
    </>
  );
}

/** Every time a ticket went to the resolver: why, who sent it, what it found and chose, and the result. */
export function ResolverPage() {
  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-6">
      <PageHeader
        icon={PAGE_ICON.Resolver}
        title="Resolver"
        description="Why each stuck ticket went to the resolver, who sent it, what it decided and what came of it."
      />
      <ProjectGate>{(project) => <ResolverBody project={project} />}</ProjectGate>
    </div>
  );
}
