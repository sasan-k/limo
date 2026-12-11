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

/** The latest summary of the ticket and a Summarize action: Haiku reads everything recorded about the ticket
 * (status changes, runs, resolver incidents, review feedback) and answers in a few bullets: what happened, what
 * failed and why, what succeeded. The latest summary stays until the next one. */
export function useTicketSummary(project: string, id: string) {
  const url = `/api/projects/${encodeURIComponent(project)}/board/${encodeURIComponent(id)}/summary`;
  const key = ["board", project, "ticket", id, "summary"];
  const queryClient = useQueryClient();
  const latest = useQuery({ queryKey: key, queryFn: () => getJson<Summary | null>(url) });
  const run = useMutation({
    mutationFn: () => postJson<Summary>(url, {}),
    onSuccess: (data) => queryClient.setQueryData(key, data),
  });
  return { latest, run };
}

export function SummarizeButton({ summary }: { summary: ReturnType<typeof useTicketSummary> }) {
  const { latest, run } = summary;
  return (
    <Button
      size="sm"
      variant="outline"
      className="bg-hue-2-bg text-hue-2-fg border-transparent hover:brightness-95"
      disabled={run.isPending}
      onClick={() => run.mutate()}
    >
      <ScrollText aria-hidden className={run.isPending ? "motion-safe:animate-pulse" : undefined} />
      {run.isPending ? "Summarizing…" : latest.data ? "Summarize again" : "Summarize"}
    </Button>
  );
}

/** The latest summary as a card; nothing before the first one. */
export function SummaryCard({ summary }: { summary: ReturnType<typeof useTicketSummary> }) {
  const { latest, run } = summary;
  const s = latest.data;
  if (run.isError) return <p className="text-tone-danger-fg text-xs">{run.error.message}</p>;
  if (!s) return null;
  return (
    <section
      aria-label="summary"
      className="bg-hue-2-bg/50 flex flex-col gap-1.5 rounded-xl p-3 ring-1 ring-hue-2-border"
    >
      <h3 className="text-hue-2-fg flex items-center gap-1.5 text-sm font-semibold">
        <ScrollText aria-hidden className="size-4" />
        Summary
      </h3>
      <Bullets text={s.text} />
      <span className="text-muted-foreground text-xs">
        {modelName(s.model)} · {formatUsd(s.cost)} · {formatTime(s.created_at)}
      </span>
    </section>
  );
}
