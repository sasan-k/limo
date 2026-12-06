import type { UseMutationResult } from "@tanstack/react-query";
import { MessageSquareText, Wand2 } from "lucide-react";
import { useState } from "react";

import type { ArchitectureOverview } from "@/api/types";
import { RichText } from "@/components/RichText";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

/** The body of `POST …/architecture/runs`. */
export type ArchitectureRunBody = {
  mode: "init-existing" | "init-new" | "refresh" | "revise";
  stack?: string;
  feedback?: string;
};
type Revise = UseMutationResult<unknown, Error, ArchitectureRunBody>;

function Comments({ overview }: { overview: ArchitectureOverview }) {
  const notes = overview.feedback ?? [];
  if (notes.length === 0) return <p className="text-muted-foreground text-sm">No new comments on the MR.</p>;
  return (
    <ul aria-label="MR comments" className="flex flex-col gap-2">
      {notes.map((n) => (
        <li key={n.id} className="bg-muted rounded-md px-3 py-2">
          <RichText text={n.body} className="text-sm" />
        </li>
      ))}
    </ul>
  );
}

/** Review feedback on the open architecture branch: the MR's new comments plus anything typed here go to
 * an architecture run that fixes context/ and pushes to the same branch (it answers on the MR). */
export function ReviewFeedback(props: { overview: ArchitectureOverview; revise: Revise }) {
  const [text, setText] = useState("");
  const { overview, revise } = props;
  const review = overview.review;
  if (!review || !review.pushed || review.state !== "open") return null;
  const hasComments = (overview.feedback ?? []).length > 0;
  const blocked = overview.blocked !== null || revise.isPending;
  const apply = () =>
    revise.mutate({ mode: "revise", feedback: text.trim() || undefined }, { onSuccess: () => setText("") });
  return (
    <section aria-label="review feedback" className="flex flex-col gap-3 rounded-lg border border-border p-4">
      <h2 className="flex items-center gap-2 text-sm font-semibold">
        <MessageSquareText aria-hidden className="size-4" />
        Review feedback
      </h2>
      <Comments overview={overview} />
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        Your feedback (optional)
        <Textarea
          maxLength={5000}
          value={text}
          placeholder="e.g. layout.md: split per module"
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <div>
        <Button size="sm" disabled={blocked || (!hasComments && text.trim() === "")} onClick={apply}>
          <Wand2 aria-hidden />
          Apply feedback
        </Button>
      </div>
    </section>
  );
}
