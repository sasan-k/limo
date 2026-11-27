import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { postJson } from "@/api/client";
import type { Requirement } from "@/api/types";
import { Button } from "@/components/ui/button";

/** Paste new requirements, changes or bugs; saving makes a new requirement document with status new. */
export function IntakeForm({ project, onSaved }: { project: string; onSaved: (id: string) => void }) {
  const queryClient = useQueryClient();
  const [body, setBody] = useState("");
  const save = useMutation({
    mutationFn: () =>
      postJson<Requirement>(`/api/projects/${encodeURIComponent(project)}/requirements`, { body }),
    onSuccess: (saved) => {
      setBody("");
      void queryClient.invalidateQueries({ queryKey: ["requirements"] });
      onSaved(saved.id);
    },
  });
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <label className="flex flex-col gap-1 text-sm font-medium">
        New requirements
        <textarea
          className="min-h-40 rounded-md border border-border bg-background p-2 font-normal"
          placeholder="Paste new features, changes or bugs…"
          value={body}
          maxLength={200_000}
          onChange={(e) => setBody(e.target.value)}
        />
      </label>
      <div className="flex items-center gap-3">
        <Button type="submit" size="sm" disabled={save.isPending || body.trim() === ""}>
          Save
        </Button>
        {save.isError && <span className="text-destructive text-sm">{save.error.message}</span>}
      </div>
    </form>
  );
}
