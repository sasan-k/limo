import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { architectureUrl } from "@/api/architecture";
import { getJson } from "@/api/client";
import type { ArchitectureOverview } from "@/api/types";
import { ArchitectureRunBar } from "@/components/ArchitectureRunBar";
import { ContextDocView } from "@/components/ContextDocView";
import { ContextFileList } from "@/components/ContextFileList";
import { EmptyState, ErrorNote, Loading } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { ProjectGate } from "@/components/ProjectGate";
import { SpecRunLog } from "@/components/SpecRunLog";
import { PAGE_ICON } from "@/lib/icons";

function Documents(props: { project: string; overview: ArchitectureOverview }) {
  const { files } = props.overview;
  const [picked, setPicked] = useState<string | null>(null);
  const selected = files.some((f) => f.path === picked) ? picked : (files[0]?.path ?? null);
  if (selected === null)
    return (
      <EmptyState icon={PAGE_ICON.Architecture}>
        No context/ on {props.overview.branch} yet. Run Init existing or Init new.
      </EmptyState>
    );
  return (
    <div className="grid gap-6 lg:grid-cols-[18rem_minmax(0,1fr)] lg:items-start">
      <section aria-label="documents" className="bg-card overflow-hidden rounded-lg shadow-xs">
        <ContextFileList files={files} selected={selected} onSelect={setPicked} />
      </section>
      <div className="bg-card min-w-0 rounded-lg shadow-xs p-5">
        <ContextDocView key={selected} project={props.project} path={selected} />
      </div>
    </div>
  );
}

function Runs({ overview }: { overview: ArchitectureOverview }) {
  if (overview.runs.length === 0) return null;
  return (
    <section aria-label="architecture runs" className="flex flex-col gap-2">
      <h2 className="text-sm font-semibold">Latest runs</h2>
      {overview.runs.map((r) => (
        <SpecRunLog key={r.run.id} spec={r} label={`architecture ${r.run.args ?? ""} run`} report />
      ))}
    </section>
  );
}

function ArchitectureBody({ project }: { project: string }) {
  const overview = useQuery({
    queryKey: ["architecture", project],
    queryFn: () => getJson<ArchitectureOverview>(architectureUrl(project)),
  });
  if (overview.isPending) return <Loading label="Loading architecture" />;
  if (overview.isError)
    return <ErrorNote message={overview.error.message} onRetry={() => void overview.refetch()} />;
  return (
    <div className="flex flex-col gap-6">
      <ArchitectureRunBar project={project} overview={overview.data} />
      <Documents project={project} overview={overview.data} />
      <Runs overview={overview.data} />
    </div>
  );
}

/** The project's context/ snapshot and ADRs: the three architecture runs, each document and its history. */
export function ArchitecturePage() {
  return (
    <>
      <PageHeader
        icon={PAGE_ICON.Architecture}
        title="Architecture"
        description="The project's context snapshot and decisions, as on its default branch. Runs push straight there."
      />
      <ProjectGate>{(project) => <ArchitectureBody project={project} />}</ProjectGate>
    </>
  );
}
