import { useMutation, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";

import { postJson } from "@/api/client";
import type { ModelList } from "@/api/types";
import { Button } from "@/components/ui/button";
import { useModels } from "@/lib/models";

function describe(list: ModelList): string {
  if (list.source === "built-in") return `${list.models.length} built-in models (not fetched yet)`;
  const when = list.fetched_at ? new Date(list.fetched_at).toLocaleString() : "";
  return `${list.models.length} models from ${list.base_url} · ${when}`;
}

/** Where the model pickers' list comes from, and a button to fetch it again from the gateway. */
export function ModelListBar() {
  const client = useQueryClient();
  const models = useModels();
  const refresh = useMutation({
    mutationFn: () => postJson<ModelList>("/api/models/refresh", {}),
    onSuccess: (data) => client.setQueryData(["models"], data),
  });
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-muted-foreground text-xs">
          {models.isSuccess ? describe(models.data) : "Loading models"}
        </span>
        <Button variant="outline" size="sm" disabled={refresh.isPending} onClick={() => refresh.mutate()}>
          <RefreshCw aria-hidden className="size-3.5" />
          Refresh models
        </Button>
      </div>
      {refresh.isError && <p className="text-tone-danger-fg text-sm">{refresh.error.message}</p>}
    </div>
  );
}
