import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";

/** What `qa http` and `qa run` keep (scripts/qa.py). */
type Kept = {
  kind: "http" | "command";
  command: string;
  status?: number;
  headers?: string[];
  body?: string;
  error?: string;
  exit?: number;
  output?: string;
};

function pretty(body: string): string {
  try {
    return JSON.stringify(JSON.parse(body), null, 2);
  } catch {
    return body;
  }
}

const BLOCK = "bg-muted overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap break-words";

/** The line under the command: how it answered. */
function answered({ kind, status, exit, headers }: Kept): string {
  if (kind === "command") return `exit ${exit}`;
  return [`HTTP ${status}`, headers?.find((h) => /^content-type:/i.test(h))].filter(Boolean).join(" · ");
}

/** A real call or command and what came back. */
function Transcript({ url }: { url: string }) {
  const kept = useQuery({
    queryKey: ["evidence", url],
    queryFn: () => getJson<Kept>(url),
    staleTime: Infinity,
  });
  if (kept.isError) return <p className="text-tone-danger-fg text-xs">{kept.error.message}</p>;
  if (!kept.data) return null;
  const { command, body, output, error } = kept.data;
  return (
    <div className="flex flex-col gap-1">
      <pre className={BLOCK}>$ {command}</pre>
      <p className="text-muted-foreground font-mono text-xs">{answered(kept.data)}</p>
      <pre tabIndex={0} aria-label="response" className={`${BLOCK} max-h-80`}>
        {error || output || pretty(body ?? "") || "(empty)"}
      </pre>
    </div>
  );
}

/** One evidence file of a check: a video, a screenshot (opens full size), or a kept call or command. */
export function Evidence({ url, file, title }: { url: string; file: string; title: string }) {
  if (file.endsWith(".webm"))
    return (
      <video
        controls
        muted
        preload="metadata"
        src={url}
        aria-label={`Video: ${title}`}
        className="w-full rounded-md border border-border"
      />
    );
  if (file.endsWith(".png"))
    return (
      <a href={url} target="_blank" rel="noreferrer" title="Open full size" className="w-full sm:w-1/2">
        <img
          src={url}
          alt={`Screenshot: ${title} (${file})`}
          loading="lazy"
          className="w-full rounded-md border border-border"
        />
      </a>
    );
  return <Transcript url={url} />;
}
