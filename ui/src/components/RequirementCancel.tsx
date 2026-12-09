import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Ban } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import type { RequirementDetail } from "@/api/types";
import { Button } from "@/components/ui/button";

function useCancel(base: string, onCancelled: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => postJson(`${base}/cancel`, {}),
    onSuccess: () => {
      for (const key of ["requirements", "requirement", "board"]) {
        void queryClient.invalidateQueries({ queryKey: [key] });
      }
      onCancelled();
    },
  });
}

/** Cancel a requirement nothing of which is built yet: it goes with all its tickets, their issues are closed
 * with a note and every file made for them is removed. Asks once more before it does. */
export function RequirementCancel(props: {
  detail: RequirementDetail;
  base: string;
  onCancelled: () => void;
}) {
  const { detail } = props;
  const [asking, setAsking] = useState(false);
  const cancel = useCancel(props.base, props.onCancelled);
  if (detail.status === "new" || detail.status === "done") return null;
  if (detail.cancel_blocker) {
    return <p className="text-muted-foreground text-xs">Cannot cancel: {detail.cancel_blocker}.</p>;
  }
  return (
    <section aria-label="cancel requirement" className="flex flex-wrap items-center gap-2">
      {asking ? (
        <>
          <span className="text-sm">
            Cancel {detail.id} and all its tickets? Their issues are closed and their files removed.
          </span>
          <Button size="sm" disabled={cancel.isPending} onClick={() => cancel.mutate()}>
            Yes, cancel it
          </Button>
          <Button size="sm" variant="outline" onClick={() => setAsking(false)}>
            Keep it
          </Button>
        </>
      ) : (
        <Button size="sm" variant="ghost" onClick={() => setAsking(true)}>
          <Ban aria-hidden />
          Cancel requirement
        </Button>
      )}
      {cancel.error && <span className="text-tone-danger-fg text-sm">{cancel.error.message}</span>}
    </section>
  );
}
