import { useMutation, useQueryClient } from "@tanstack/react-query";
import { MessagesSquare, Send } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import type { RequirementDetail } from "@/api/types";
import { agentHue, HUE_SOFT } from "@/lib/hues";
import { AgentIcon } from "@/lib/icons";
import { cn } from "@/lib/utils";
import { RichText } from "@/components/RichText";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

export const FEEDBACK_FILE = "feedback.md";

export type FeedbackEntry = { n: number; at: string; text: string; reply: string | null };

const HEAD = /^## Feedback (\d+)(?: — (.*))?$/;
const REPLY = /^\*\*Reply:\*\*\s*(.*)$/;

/** feedback.md as entries: each `## Feedback n — time` section, its text and spec's `**Reply:**` line. */
export function feedbackEntries(markdown: string): FeedbackEntry[] {
  const entries: FeedbackEntry[] = [];
  let lines: string[] = [];
  const close = () => {
    const last = entries[entries.length - 1];
    if (last) last.text = lines.join("\n").trim();
    lines = [];
  };
  for (const raw of markdown.split("\n")) {
    const head = HEAD.exec(raw);
    const reply = REPLY.exec(raw.trim());
    if (head) {
      close();
      entries.push({ n: Number(head[1]), at: head[2] ?? "", text: "", reply: null });
    } else if (reply && entries.length > 0) entries[entries.length - 1]!.reply = reply[1]!;
    else if (entries.length > 0) lines.push(raw);
  }
  close();
  return entries;
}

function Entry({ entry, pending }: { entry: FeedbackEntry; pending: boolean }) {
  return (
    <li className="flex flex-col gap-1.5">
      <div className="bg-muted flex flex-col gap-1 rounded-md px-3 py-2">
        <span className="text-muted-foreground text-xs">{entry.at || `Feedback ${entry.n}`}</span>
        <RichText text={entry.text} className="text-sm" />
      </div>
      {(entry.reply || pending) && (
        <div
          className={cn(
            "ml-6 flex items-start gap-2 rounded-md px-3 py-2 text-sm",
            HUE_SOFT[agentHue("spec")],
          )}
        >
          <AgentIcon agent="spec" className="mt-0.5 size-3.5 shrink-0" />
          <span>{entry.reply ?? "Spec is revising the tickets…"}</span>
        </div>
      )}
    </li>
  );
}

function FeedbackForm({ base }: { base: string }) {
  const [text, setText] = useState("");
  const queryClient = useQueryClient();
  const send = useMutation({
    mutationFn: () => postJson(`${base}/revise`, { text }),
    onSuccess: () => {
      setText("");
      void queryClient.invalidateQueries({ queryKey: ["requirements"] });
      void queryClient.invalidateQueries({ queryKey: ["requirement"] });
    },
  });
  return (
    <div className="flex flex-col gap-2">
      <Textarea
        aria-label="feedback on the tickets"
        placeholder="What should change in these tickets? e.g. split the UI into its own ticket"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="flex items-center gap-2">
        <Button size="sm" disabled={text.trim() === "" || send.isPending} onClick={() => send.mutate()}>
          <Send aria-hidden />
          Revise tickets
        </Button>
        <span className="text-muted-foreground text-xs">
          Spec rewrites the tickets; the current ones may go.
        </span>
      </div>
      {send.error && <span className="text-tone-danger-fg text-sm">{send.error.message}</span>}
    </div>
  );
}

/** Talk to spec about the tickets it wrote: the feedback so far with spec's replies, and (while none of the
 * tickets was queued or started) a box to send more, which runs spec again. */
export function RequirementRevise({ detail, base }: { detail: RequirementDetail; base: string }) {
  const file = detail.files.find((f) => f.path === FEEDBACK_FILE)?.content ?? "";
  const entries = feedbackEntries(file);
  if (entries.length === 0 && !detail.revisable) return null;
  const specifying = detail.status === "specifying";
  return (
    <section aria-label="feedback on the tickets" className="flex flex-col gap-3">
      <h3 className="text-hue-4-fg flex items-center gap-1.5 text-sm font-semibold">
        <MessagesSquare aria-hidden className="size-4" />
        Feedback on the tickets
      </h3>
      {entries.length > 0 && (
        <ol className="flex flex-col gap-3">
          {entries.map((e, i) => (
            <Entry key={e.n} entry={e} pending={specifying && i === entries.length - 1} />
          ))}
        </ol>
      )}
      {detail.revisable && <FeedbackForm base={base} />}
    </section>
  );
}
