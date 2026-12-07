import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, LoaderCircle, RotateCcw, Sparkles } from "lucide-react";

import { postJson, putJson } from "@/api/client";
import type { RequirementDetail } from "@/api/types";
import { Notice } from "@/components/Notice";
import { RichText } from "@/components/RichText";
import { Button } from "@/components/ui/button";

export const SUMMARY_FILE = "summary.md";
export const GUIDE_FILE = "check.md";

function fileText(detail: RequirementDetail, path: string): string | undefined {
  return detail.files.find((f) => f.path === path)?.content;
}

/** Spec's plain-language summary of what the requirement changes, at the top of the page. */
export function RequirementSummary({ detail }: { detail: RequirementDetail }) {
  const text = fileText(detail, SUMMARY_FILE);
  if (!text) return null;
  return (
    <section
      aria-label="what this changes"
      className="bg-tone-info-bg text-tone-info-fg flex flex-col gap-1 rounded-md px-4 py-3"
    >
      <RichText text={text} className="text-sm leading-relaxed" />
    </section>
  );
}

type Line =
  | { kind: "heading"; text: string; level: number }
  | { kind: "check"; text: string; checked: boolean; item: number }
  | { kind: "text"; text: string };

const CHECK = /^\s*[-*] \[([ xX])\]\s*(.*)$/;
const HEADING = /^(#{1,6})\s+(.*)$/;

/** check.md as lines: headings, checklist items (numbered in order, as the engine counts them) and text. */
export function guideLines(markdown: string): Line[] {
  let item = 0;
  const lines: Line[] = [];
  for (const raw of markdown.split("\n")) {
    const check = CHECK.exec(raw);
    const heading = HEADING.exec(raw);
    if (check) lines.push({ kind: "check", text: check[2]!, checked: check[1] !== " ", item: item++ });
    else if (heading) lines.push({ kind: "heading", text: heading[2]!, level: heading[1]!.length });
    else if (raw.trim()) lines.push({ kind: "text", text: raw.replace(/^\s*[-*]\s+/, "• ") });
  }
  return lines;
}

function useGuideActions(base: string) {
  const queryClient = useQueryClient();
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["requirement"] });
  return {
    write: useMutation({ mutationFn: () => postJson(`${base}/guide`, {}), onSuccess: refresh }),
    tick: useMutation({
      mutationFn: (v: { item: number; checked: boolean }) =>
        putJson(`${base}/guide/items/${v.item}`, { checked: v.checked }),
      onSuccess: refresh,
    }),
  };
}

type Actions = ReturnType<typeof useGuideActions>;

function GuideLine({ line, actions }: { line: Line; actions: Actions }) {
  if (line.kind === "heading") {
    const big = line.level === 1;
    return (
      <h4 className={big ? "text-sm font-semibold" : "mt-2 text-xs font-semibold uppercase"}>{line.text}</h4>
    );
  }
  if (line.kind === "text") return <p className="text-sm">{line.text}</p>;
  return (
    <label className="flex items-start gap-2 text-sm">
      <input
        type="checkbox"
        className="mt-1"
        checked={line.checked}
        disabled={actions.tick.isPending}
        onChange={(e) => actions.tick.mutate({ item: line.item, checked: e.target.checked })}
      />
      <span className={line.checked ? "text-muted-foreground line-through" : undefined}>{line.text}</span>
    </label>
  );
}

function GuideRunning({ queued }: { queued: boolean }) {
  return (
    <p className="text-muted-foreground flex items-center gap-1.5 text-sm">
      <LoaderCircle aria-hidden className="size-4 motion-safe:animate-spin" />
      {queued ? "Waiting for a free agent slot to write the guide." : "Writing the guide…"}
    </p>
  );
}

/** Why there is no guide yet: its run failed (with the reason), or it has not started. */
function MissingGuide({ run }: { run: RequirementDetail["guide"] }) {
  const text =
    run?.status === "failed"
      ? `The guide run failed: ${run.error ?? "no reason given"}`
      : "Limo writes it on its own when an agent slot is free.";
  const tone = run?.status === "failed" ? "text-tone-danger-fg" : "text-muted-foreground";
  return <span className={`${tone} text-sm`}>{text}</span>;
}

function GuideState({ detail, actions }: { detail: RequirementDetail; actions: Actions }) {
  const run = detail.guide;
  if (run?.status === "queued" || run?.status === "running")
    return <GuideRunning queued={run.status === "queued"} />;
  const written = fileText(detail, GUIDE_FILE) !== undefined;
  const Icon = written ? RotateCcw : Sparkles;
  return (
    <div className="flex flex-wrap items-center gap-2">
      {!written && <MissingGuide run={run} />}
      <Button
        size="sm"
        variant="outline"
        disabled={actions.write.isPending}
        onClick={() => actions.write.mutate()}
      >
        <Icon aria-hidden />
        {written ? "Write guide again" : "Write guide"}
      </Button>
      {actions.write.error && (
        <span className="text-tone-danger-fg text-sm">{actions.write.error.message}</span>
      )}
    </div>
  );
}

/** A done requirement's production check guide (check.md): a checklist to tick while testing the release. */
export function RequirementGuide({ detail, base }: { detail: RequirementDetail; base: string }) {
  const actions = useGuideActions(base);
  if (detail.status !== "done") return null;
  const text = fileText(detail, GUIDE_FILE);
  return (
    <section aria-label="how to check it in production" className="flex flex-col gap-2">
      <h3 className="text-hue-4-fg flex items-center gap-1.5 text-sm font-semibold">
        <ClipboardCheck aria-hidden className="size-4" />
        How to check it in production
      </h3>
      {text ? (
        <div className="flex flex-col gap-1.5 rounded-md border border-border p-4">
          {guideLines(text).map((line, i) => (
            <GuideLine key={i} line={line} actions={actions} />
          ))}
        </div>
      ) : (
        <Notice tone="info" icon={ClipboardCheck}>
          <p>Every ticket is done. A short checklist for testing this in production comes next.</p>
        </Notice>
      )}
      <GuideState detail={detail} actions={actions} />
      {actions.tick.error && (
        <span className="text-tone-danger-fg text-sm">{actions.tick.error.message}</span>
      )}
    </section>
  );
}
