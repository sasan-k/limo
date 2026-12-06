import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { TrendingUp } from "lucide-react";
import { useState } from "react";

import { getJson, postJson, putJson } from "@/api/client";
import type { components } from "@/api/schema";
import type { InboxItem } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type TicketBudget = components["schemas"]["TicketBudget"];

/** Which limit a budget hold hit: `ticket`, or the agent named in "build budget reached: …". */
function limitHit(reason: string): string {
  return /^(\w+) budget reached/.exec(reason)?.[1] ?? "ticket";
}

const dollars = (text: string | undefined) => Number((text ?? "").replace(/[^\d.]/g, "")) || 0;

function useBudget(item: InboxItem) {
  const path = `/api/projects/${encodeURIComponent(item.project)}/tickets/${encodeURIComponent(item.ticket ?? "")}/budget`;
  const budget = useQuery({ queryKey: ["budget", path], queryFn: () => getJson<TicketBudget>(path) });
  return { path, budget };
}

/** PUT the raised limit, then continue the held ticket. */
function useRaise(item: InboxItem, path: string, hit: string, amount: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const body = hit === "ticket" ? { amount: Number(amount) } : { amount: Number(amount), agent: hit };
      await putJson(path, body);
      await postJson(`/api/inbox/${encodeURIComponent(item.id)}/continue`, {});
    },
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["inbox"] }),
  });
}

/** Raise this ticket's budget (the limit the hold hit: the whole ticket, or the agent that ran out), then
 * continue it; other tickets keep the defaults from Settings. */
export function RaiseBudget({ item }: { item: InboxItem }) {
  const { path, budget } = useBudget(item);
  const hit = limitHit(item.reason);
  const line = hit === "ticket" ? budget.data?.ticket : budget.data?.agents[hit];
  const [typed, setTyped] = useState("");
  const amount = typed || String(Math.max(1, dollars(line?.budget) * 2));
  const raise = useRaise(item, path, hit, amount);
  const label = hit === "ticket" ? `${item.ticket} budget` : `${hit} budget on ${item.ticket}`;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <label className="flex items-center gap-2 font-medium">
        {label} ($)
        <Input
          className="w-24"
          type="number"
          min={1}
          max={10000}
          value={amount}
          onChange={(e) => setTyped(e.target.value)}
        />
      </label>
      {line && (
        <span className="text-muted-foreground text-xs">
          spent {line.spent} of {line.budget}
        </span>
      )}
      <Button size="sm" disabled={raise.isPending || !(Number(amount) > 0)} onClick={() => raise.mutate()}>
        <TrendingUp aria-hidden />
        Raise and continue
      </Button>
      {raise.isError && <span className="text-tone-danger-fg">{raise.error.message}</span>}
    </div>
  );
}
