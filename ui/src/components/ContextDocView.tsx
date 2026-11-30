import { useQuery } from "@tanstack/react-query";
import { GitCommitHorizontal } from "lucide-react";
import { useState, type ReactNode } from "react";

import { useArchitectureUrl } from "@/api/architecture";
import { getJson } from "@/api/client";
import type { ContextDiff, ContextDoc, ContextVersion } from "@/api/types";
import { ErrorNote, Loading } from "@/components/Notice";
import { RichText } from "@/components/RichText";
import { Button } from "@/components/ui/button";
import { formatTime } from "@/lib/format";
import { cn } from "@/lib/utils";

const PRE = "bg-muted max-h-[32rem] overflow-auto rounded-md p-4 text-xs leading-relaxed whitespace-pre-wrap";

function lineClass(line: string): string {
  if (line.startsWith("+") && !line.startsWith("+++")) return "text-tone-success-fg";
  if (line.startsWith("-") && !line.startsWith("---")) return "text-tone-danger-fg";
  return line.startsWith("@@") ? "text-muted-foreground" : "";
}

function Document({ project, path }: { project: string; path: string }) {
  const { url, repo } = useArchitectureUrl(project);
  const doc = useQuery({
    queryKey: ["architecture", "file", project, repo, path],
    queryFn: () => getJson<ContextDoc>(url("file", { path })),
  });
  if (doc.isPending) return <Loading label={`Loading ${path}`} />;
  if (doc.isError) return <ErrorNote message={doc.error.message} onRetry={() => void doc.refetch()} />;
  return <RichText text={doc.data.content} className={cn(PRE, "font-sans text-sm")} />;
}

function Diff(props: { project: string; path: string; version: string }) {
  const { project, path, version } = props;
  const { url, repo } = useArchitectureUrl(project);
  const diff = useQuery({
    queryKey: ["architecture", "diff", project, repo, path, version],
    queryFn: () => getJson<ContextDiff>(url("diff", { path, version })),
  });
  if (diff.isPending) return <Loading label="Loading changes" />;
  if (diff.isError) return <ErrorNote message={diff.error.message} />;
  return (
    <pre aria-label={`changes in ${version.slice(0, 7)}`} className={PRE}>
      {diff.data.diff.split("\n").map((line, i) => (
        <div key={i} className={lineClass(line)}>
          {line || " "}
        </div>
      ))}
    </pre>
  );
}

function VersionRow(props: { v: ContextVersion; open: boolean; onToggle: () => void; children: ReactNode }) {
  return (
    <li className="flex flex-col gap-1 border-t border-border py-2 first:border-t-0">
      <button
        type="button"
        aria-expanded={props.open}
        className="hover:bg-muted focus-visible:ring-ring flex flex-col items-start gap-0.5 rounded-md px-2 py-1 text-left outline-none focus-visible:ring-2"
        onClick={props.onToggle}
      >
        <span className="flex items-center gap-2 text-sm">
          <GitCommitHorizontal aria-hidden className="text-muted-foreground size-4" />
          {props.v.message}
        </span>
        <span className="text-muted-foreground font-mono text-xs">
          {props.v.version.slice(0, 7)} · {formatTime(props.v.saved_at)}
        </span>
      </button>
      {props.open && props.children}
    </li>
  );
}

function History({ project, path }: { project: string; path: string }) {
  const { url, repo } = useArchitectureUrl(project);
  const [open, setOpen] = useState<string | null>(null);
  const history = useQuery({
    queryKey: ["architecture", "history", project, repo, path],
    queryFn: () => getJson<ContextVersion[]>(url("history", { path })),
  });
  if (history.isPending) return <Loading label="Loading history" />;
  if (history.isError) return <ErrorNote message={history.error.message} />;
  return (
    <ol aria-label="history" className="flex flex-col">
      {history.data.map((v) => (
        <VersionRow
          key={v.version}
          v={v}
          open={open === v.version}
          onToggle={() => setOpen(open === v.version ? null : v.version)}
        >
          <Diff project={project} path={path} version={v.version} />
        </VersionRow>
      ))}
    </ol>
  );
}

/** One context/ file as it is on the default branch, or its versions with what each one changed. */
export function ContextDocView({ project, path }: { project: string; path: string }) {
  const [tab, setTab] = useState<"document" | "history">("document");
  return (
    <article aria-label={path} className="flex max-w-3xl flex-col gap-4">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-mono text-sm font-semibold">{path}</h2>
        <div role="group" aria-label="view" className="flex gap-1">
          {(["document", "history"] as const).map((t) => (
            <Button
              key={t}
              size="sm"
              variant={tab === t ? "outline" : "ghost"}
              aria-pressed={tab === t}
              onClick={() => setTab(t)}
            >
              {t === "document" ? "Document" : "History"}
            </Button>
          ))}
        </div>
      </header>
      {tab === "document" ? (
        <Document project={project} path={path} />
      ) : (
        <History project={project} path={path} />
      )}
    </article>
  );
}
