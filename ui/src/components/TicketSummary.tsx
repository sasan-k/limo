import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ScrollText } from "lucide-react";

import { getJson, postJson } from "@/api/client";
import type { TicketSummary as Summary } from "@/api/types";
import { Button } from "@/components/ui/button";
import { formatTime, formatUsd } from "@/lib/format";

/** "claude-haiku-5-5" → "Haiku 5.5". */
function modelName(model: string): string {
  const m = /^claude-([a-z]+)-(\d+)-(\d+)/.exec(model);
  return m ? `${m[1]![0]!.toUpperCase()}${m[1]!.slice(1)} ${m[2]}.${m[3]}` : model;
}

/** The model's markdown bullets as a list; emphasis marks dropped, any other line kept as its own item. */
function Bullets({ text }: { text: string }) {
  const items = text
    .split("\n")
    .map((line) =>
      line
        .replace(/^\s*(?:[-*•]|\d+\.)\s+/, "")
        .replace(/\*\*|__|`/g, "")
        .trim(),
    )
    .filter(Boolean);
  return (
    <ul className="flex list-disc flex-col gap-1 pl-5 text-sm">
      {items.map((item, i) => (
        <li key={i}>{item}</li>
      ))}
    </ul>
  );
}

/** Summarize: Haiku reads everything recorded about the ticket (status changes, runs, resolver incidents,
 * review feedback) and answers in a few bullets: what happened, what failed and why, what succeeded. The
 * latest summary stays until the next one. */
export function TicketSummary({ project, id }: { project: string; id: string }) {
  const url = `/api/projects/${encodeURIComponent(project)}/board/${encodeURIComponent(id)}/summary`;
  const key = ["board", project, "ticket", id, "summary"];
  const queryClient = useQueryClient();
  const latest = useQuery({ queryKey: key, queryFn: () => getJson<Summary | null>(url) });
  const run = useMutation({
    mutationFn: () => postJson<Summary>(url, {}),
    onSuccess: (data) => queryClient.setQueryData(key, data),
  });
  const s = latest.data;
  return (
    <section aria-label="summary" className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-hue-4-fg text-sm font-semibold">Summary</h3>
        <Button size="sm" variant="outline" disabled={run.isPending} onClick={() => run.mutate()}>
          <ScrollText aria-hidden className={run.isPending ? "motion-safe:animate-pulse" : undefined} />
          {run.isPending ? "Summarizing…" : s ? "Summarize again" : "Summarize"}
        </Button>
      </div>
      {run.isError && <p className="text-tone-danger-fg text-xs">{run.error.message}</p>}
      {s ? (
        <div className="bg-muted flex flex-col gap-1.5 rounded-md p-3">
          <Bullets text={s.text} />
          <span className="text-muted-foreground text-xs">
            {modelName(s.model)} · {formatUsd(s.cost)} · {formatTime(s.created_at)}
          </span>
        </div>
      ) : (
        !run.isPending && (
          <p className="text-muted-foreground text-sm">
            What happened to this ticket so far, in a few bullets.
          </p>
        )
      )}
    </section>
  );
}
