import { useQuery } from "@tanstack/react-query";
import { ExternalLink, Hand } from "lucide-react";

import { getJson } from "@/api/client";
import type { InboxItem, Run } from "@/api/types";
import { RichText } from "@/components/RichText";

const EXCERPT_LINES = 12;

/** The first lines of a run's output: what the stage said when it stopped. */
function excerpt(output: string): string {
  const lines = output.trim().split("\n");
  return lines.length > EXCERPT_LINES ? `${lines.slice(0, EXCERPT_LINES).join("\n")}\n…` : lines.join("\n");
}

function HowToAnswer({ link }: { link?: string | null }) {
  return (
    <p className="text-muted-foreground flex flex-wrap items-center gap-x-3 text-xs">
      Answer it with Continue in the Inbox.
      {link && (
        <a
          href={link}
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center gap-1 hover:underline"
        >
          Open issue <ExternalLink aria-hidden className="size-3" />
        </a>
      )}
    </p>
  );
}

/** What the ticket waits on: the open inbox item (question, issue link) and what its latest stage reported,
 * so a stuck ticket explains itself here. Nothing when it waits on no one. */
export function TicketHold({ project, ticket, runs }: { project: string; ticket: string; runs: Run[] }) {
  const inbox = useQuery({ queryKey: ["inbox"], queryFn: () => getJson<InboxItem[]>("/api/inbox") });
  const item = (Array.isArray(inbox.data) ? inbox.data : []).find(
    (i) => i.project === project && i.ticket === ticket,
  );
  if (!item) return null;
  const stage = runs.find((r) => r.agent !== "resolver" && r.output);
  return (
    <section
      aria-label="waiting for you"
      className="border-tone-warning-border bg-tone-warning-bg flex flex-col gap-2 rounded-md border p-3 text-sm"
    >
      <h3 className="text-tone-warning-fg flex items-center gap-1.5 font-semibold">
        <Hand aria-hidden className="size-4" />
        Waiting for you ({item.kind})
      </h3>
      <p className="font-medium">{item.reason}</p>
      {item.detail && <p className="text-muted-foreground">{item.detail}</p>}
      {stage?.output && (
        <div className="flex flex-col gap-1">
          <span className="text-muted-foreground text-xs">
            Latest <span className="font-semibold capitalize">{stage.agent}</span> run said:
          </span>
          <RichText text={excerpt(stage.output)} className="bg-background/70 rounded-md p-2 text-xs" />
        </div>
      )}
      <HowToAnswer link={item.link} />
    </section>
  );
}
