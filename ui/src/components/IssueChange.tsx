import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleDot, Download } from "lucide-react";

import { postJson } from "@/api/client";
import type { RequirementDetail } from "@/api/types";
import { Notice } from "@/components/Notice";
import { Button } from "@/components/ui/button";

const SAYS = {
  update: "Bring it in to rewrite this request from the issue.",
  revise: "Bring it in to revise the tickets with the issue's new text (spec runs again).",
  none: "Work on its tickets has started, so the change is not brought in. Talk it over on the MR.",
} as const;

/** The imported issue changed since it was brought in: what it says now, and Bring in changes. */
export function IssueChange({ detail, base }: { detail: RequirementDetail; base: string }) {
  const queryClient = useQueryClient();
  const bring = useMutation({
    mutationFn: () => postJson(`${base}/source`, {}),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["requirements"] });
      void queryClient.invalidateQueries({ queryKey: ["requirement"] });
    },
  });
  const change = detail.source_change;
  if (!change || !detail.source) return null;
  return (
    <Notice
      tone="warning"
      icon={CircleDot}
      action={
        change.action === "none" ? undefined : (
          <Button size="sm" variant="outline" disabled={bring.isPending} onClick={() => bring.mutate()}>
            <Download aria-hidden />
            Bring in changes
          </Button>
        )
      }
    >
      <p>
        Issue #{detail.source.number} changed since it was imported. {SAYS[change.action]}
      </p>
      <details>
        <summary className="cursor-pointer text-xs">What it says now</summary>
        <pre className="mt-1 max-h-60 overflow-auto text-xs whitespace-pre-wrap">{change.text}</pre>
      </details>
      {bring.isError && <span className="text-tone-danger-fg text-sm">{bring.error.message}</span>}
    </Notice>
  );
}
