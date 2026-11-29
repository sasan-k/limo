import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { GitCommitHorizontal, RotateCcw } from "lucide-react";

import { getJson, postJson } from "@/api/client";
import { fileUrl } from "@/api/prompts";
import type { PromptFile, PromptVersion } from "@/api/types";
import { ErrorNote, Loading } from "@/components/Notice";
import { Button } from "@/components/ui/button";
import { formatTime } from "@/lib/format";

function VersionItem(props: { v: PromptVersion; current: boolean; busy: boolean; onRollback: () => void }) {
  const short = props.v.version.slice(0, 7);
  return (
    <li className="flex flex-col gap-1.5 border-t border-border px-4 py-3 first:border-t-0">
      <span className="flex items-center gap-2">
        <GitCommitHorizontal aria-hidden className="text-muted-foreground size-4" />
        <span className="font-mono text-xs">{short}</span>
        {props.current && <span className="text-muted-foreground text-xs">current</span>}
      </span>
      <span className="text-muted-foreground text-xs">
        {formatTime(props.v.saved_at)} · {props.v.message}
      </span>
      {!props.current && (
        <Button
          variant="outline"
          size="sm"
          className="w-fit"
          disabled={props.busy}
          onClick={props.onRollback}
        >
          <RotateCcw aria-hidden />
          Roll back to {short}
        </Button>
      )}
    </li>
  );
}

/** Versions of one file, newest first; Roll back restores one as a new version (REQ-43). */
export function PromptHistory({ agent, path }: { agent: string; path: string }) {
  const queryClient = useQueryClient();
  const history = useQuery({
    queryKey: ["prompt-history", agent, path],
    queryFn: () => getJson<PromptVersion[]>(fileUrl(agent, path, "history")),
  });
  const rollback = useMutation({
    mutationFn: (version: string) => postJson<PromptFile>(fileUrl(agent, path, "rollback"), { version }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["prompt"] });
      void queryClient.invalidateQueries({ queryKey: ["prompt-history"] });
    },
  });
  if (history.isPending) return <Loading label="Loading history" />;
  if (history.isError) return <ErrorNote message={history.error.message} />;
  return (
    <section
      aria-label="history"
      className="bg-card flex flex-col overflow-hidden rounded-lg shadow-xs text-sm"
    >
      <h2 className="border-b border-border px-4 py-2.5 font-semibold">History</h2>
      {rollback.isError && <ErrorNote message={rollback.error.message} />}
      <ol className="flex flex-col">
        {history.data.map((v, i) => (
          <VersionItem
            key={v.version}
            v={v}
            current={i === 0}
            busy={rollback.isPending}
            onRollback={() => rollback.mutate(v.version)}
          />
        ))}
      </ol>
    </section>
  );
}
