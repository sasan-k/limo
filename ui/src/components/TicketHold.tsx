import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ExternalLink, Hand } from "lucide-react";
import { useState } from "react";

import { getJson, postJson } from "@/api/client";
import type { InboxItem } from "@/api/types";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const KIND: Record<string, string> = {
  todo: "Only you can do this",
  escalation: "The resolver needs a decision",
  question: "Spec question",
  budget: "Budget",
};

/** A fix pass's ❓ item reads `n. "<ask>" → <why it cannot>`: the ask as the title, the rest as the detail. */
export function splitItem(reason: string): { title: string; more: string | null } {
  const m = /^\s*(?:\d+\.\s*)?(.+?)\s*→\s*([\s\S]+)$/.exec(reason);
  if (!m) return { title: reason, more: null };
  return { title: m[1]!.replace(/^["“](.*)["”]$/, "$1"), more: m[2]!.trim() };
}

function useDone(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => postJson(`/api/inbox/${encodeURIComponent(id)}/continue`, {}),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["inbox"] }),
  });
}

function Clamped({ text }: { text: string }) {
  const [all, setAll] = useState(false);
  const long = text.length > 180;
  return (
    <p className="text-muted-foreground text-sm">
      <span className={cn(!all && "line-clamp-2")}>{text}</span>
      {long && (
        <button
          type="button"
          className="hover:text-foreground text-xs underline"
          onClick={() => setAll((a) => !a)}
        >
          {all ? "Show less" : "Show more"}
        </button>
      )}
    </p>
  );
}

function Item({ item }: { item: InboxItem }) {
  const done = useDone(item.id);
  const { title, more } = splitItem(item.reason);
  return (
    <li className="flex flex-col gap-1">
      <span className="text-tone-warning-fg text-xs font-medium">{KIND[item.kind] ?? item.kind}</span>
      <span className="text-sm font-medium">{title}</span>
      {more && <Clamped text={more} />}
      <span className="flex flex-wrap items-center gap-3 text-xs">
        {item.kind === "todo" ? (
          <Button size="sm" variant="outline" disabled={done.isPending} onClick={() => done.mutate()}>
            <Check aria-hidden />
            Done
          </Button>
        ) : (
          <span className="text-muted-foreground">Answer it in the Inbox.</span>
        )}
        {item.link && (
          <a
            href={item.link}
            target="_blank"
            rel="noopener noreferrer"
            className="text-muted-foreground hover:text-foreground flex items-center gap-1"
          >
            {item.kind === "todo" ? "Open MR" : "Open issue"} <ExternalLink aria-hidden className="size-3" />
          </a>
        )}
        {done.isError && <span className="text-tone-danger-fg">{done.error.message}</span>}
      </span>
    </li>
  );
}

/** What the ticket waits on you for: each open Inbox item of it (not approvals: those have their own box),
 * short: what is asked, its detail folded to two lines, and Done for a to-do. Nothing when none. */
export function TicketHold({ project, ticket }: { project: string; ticket: string }) {
  const inbox = useQuery({ queryKey: ["inbox"], queryFn: () => getJson<InboxItem[]>("/api/inbox") });
  const items = (Array.isArray(inbox.data) ? inbox.data : []).filter(
    (i) => i.project === project && i.ticket === ticket && i.kind !== "approval",
  );
  if (items.length === 0) return null;
  return (
    <section
      aria-label="waiting for you"
      className="border-tone-warning-border flex flex-col gap-3 rounded-xl border p-3"
    >
      <h3 className="text-tone-warning-fg flex items-center gap-1.5 text-sm font-semibold">
        <Hand aria-hidden className="size-4" />
        Waiting on you{items.length > 1 && ` · ${items.length}`}
      </h3>
      <ul className="flex flex-col gap-3">
        {items.map((i) => (
          <Item key={i.id} item={i} />
        ))}
      </ul>
    </section>
  );
}
