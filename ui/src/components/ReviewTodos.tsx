import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, ListTodo } from "lucide-react";

import { postJson } from "@/api/client";
import type { ReviewNote } from "@/api/types";
import { RichText } from "@/components/RichText";
import { Button } from "@/components/ui/button";

function useDone() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => postJson(`/api/inbox/${encodeURIComponent(id)}/continue`, {}),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["architecture"] });
      void queryClient.invalidateQueries({ queryKey: ["inbox"] });
    },
  });
}

/** What feedback runs could not do themselves (also in the Inbox): open until marked done. */
export function ReviewTodos({ todos }: { todos: ReviewNote[] }) {
  const done = useDone();
  if (todos.length === 0) return null;
  return (
    <section aria-label="needs you" className="flex flex-col gap-3 rounded-lg border border-border p-4">
      <h2 className="flex items-center gap-2 text-sm font-semibold">
        <ListTodo aria-hidden className="size-4" />
        Needs you
      </h2>
      <ul className="flex flex-col gap-2">
        {todos.map((t) => (
          <li key={t.id} className="bg-muted flex items-start gap-3 rounded-md px-3 py-2">
            <RichText text={t.body} className="flex-1 text-sm" />
            <Button size="sm" variant="outline" disabled={done.isPending} onClick={() => done.mutate(t.id)}>
              <Check aria-hidden />
              Done
            </Button>
          </li>
        ))}
      </ul>
      {done.isError && <p className="text-tone-danger-fg text-sm">{done.error.message}</p>}
    </section>
  );
}
