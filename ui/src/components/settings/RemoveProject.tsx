import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState } from "react";

import { deleteResource } from "@/api/client";
import { Field } from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

/** Removes the project from Limo: its runs, costs and local workspace. The remote repo is not touched. */
export function RemoveProject({ project }: { project: string }) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [typed, setTyped] = useState("");
  const remove = useMutation({
    mutationFn: () => deleteResource(`/api/projects/${encodeURIComponent(project)}`),
    onSuccess: () => void queryClient.invalidateQueries(),
  });
  if (!confirming)
    return (
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-muted-foreground text-xs">
          Deletes its runs, costs and local workspace from Limo. The remote repo stays as it is.
        </p>
        <Button variant="outline" size="sm" onClick={() => setConfirming(true)}>
          <Trash2 aria-hidden />
          Remove project
        </Button>
      </div>
    );
  return (
    <div className="flex flex-wrap items-end gap-2">
      <div className="w-60">
        <Field label={`Type ${project} to confirm`}>
          <Input value={typed} onChange={(e) => setTyped(e.target.value)} />
        </Field>
      </div>
      <Button size="sm" disabled={typed !== project || remove.isPending} onClick={() => remove.mutate()}>
        <Trash2 aria-hidden />
        Remove {project}
      </Button>
      <Button variant="ghost" size="sm" onClick={() => setConfirming(false)}>
        Cancel
      </Button>
      {remove.isError && <p className="text-tone-danger-fg w-full text-sm">{remove.error.message}</p>}
    </div>
  );
}
