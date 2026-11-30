import { useQuery } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import { useState } from "react";

import { getJson } from "@/api/client";
import { fileUrl } from "@/api/prompts";
import type { Agent, PromptFile } from "@/api/types";
import { ErrorNote } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { PromptEditor } from "@/components/PromptEditor";
import { PromptHistory } from "@/components/PromptHistory";
import { Select } from "@/components/Select";
import { agentIcon, PAGE_ICON } from "@/lib/icons";

function usePromptQueries(agent: string, path: string) {
  const agents = useQuery({ queryKey: ["agents"], queryFn: () => getJson<Agent[]>("/api/agents") });
  const files = useQuery({
    queryKey: ["prompt-files", agent],
    queryFn: () => getJson<string[]>(`/api/agents/${encodeURIComponent(agent)}/files`),
  });
  const file = useQuery({
    queryKey: ["prompt", agent, path],
    queryFn: () => getJson<PromptFile>(fileUrl(agent, path)),
  });
  return { agents, files, file };
}

/** View and edit each agent's prompt and reference files, with versions (REQ-42, REQ-43). */
export function PromptsPage() {
  const [agent, setAgent] = useState("build");
  const [path, setPath] = useState("SKILL.md");
  const { agents, files, file } = usePromptQueries(agent, path);
  const pickers = (
    <>
      <Select
        label="Agent"
        icon={agentIcon(agent)}
        value={agent}
        options={agents.data?.map((a) => a.name) ?? [agent]}
        onChange={(v) => {
          setAgent(v);
          setPath("SKILL.md");
        }}
      />
      <Select label="File" icon={FileText} value={path} options={files.data ?? [path]} onChange={setPath} />
    </>
  );
  return (
    <>
      <PageHeader
        icon={PAGE_ICON.Prompts}
        title="Prompts"
        description="Each agent's prompt and reference files. Every save is a new version."
        actions={pickers}
      />
      {file.isError && <ErrorNote message={file.error.message} onRetry={() => void file.refetch()} />}
      {file.data && (
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <PromptEditor key={`${agent}/${path}/${file.data.version}`} file={file.data} />
          <PromptHistory agent={agent} path={path} />
        </div>
      )}
    </>
  );
}
