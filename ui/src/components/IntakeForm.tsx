import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import type { Requirement } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

function IntakeHeading() {
  return (
    <div className="flex flex-col gap-1">
      <h2 className="text-base font-semibold">New requirement document</h2>
      <p className="text-muted-foreground text-sm">Spec reads it when you press Create tickets.</p>
    </div>
  );
}

function useSaveRequirement(project: string, body: string, onSaved: (id: string) => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      postJson<Requirement>(`/api/projects/${encodeURIComponent(project)}/requirements`, { body }),
    onSuccess: (saved) => {
      void queryClient.invalidateQueries({ queryKey: ["requirements"] });
      onSaved(saved.id);
    },
  });
}

/** Paste new requirements, changes or bugs; saving makes a new requirement document with status new. */
export function IntakeForm({ project, onSaved }: { project: string; onSaved: (id: string) => void }) {
  const [body, setBody] = useState("");
  const save = useSaveRequirement(project, body, (id) => {
    setBody("");
    onSaved(id);
  });
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <IntakeHeading />
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        New requirements
        <Textarea
          className="min-h-56"
          placeholder="Paste new features, changes or bugs…"
          value={body}
          maxLength={200_000}
          onChange={(e) => setBody(e.target.value)}
        />
      </label>
      <div className="flex items-center gap-3">
        <Button type="submit" size="sm" disabled={save.isPending || body.trim() === ""}>
          <Save aria-hidden />
          Save
        </Button>
        {save.isError && <span className="text-tone-danger-fg text-sm">{save.error.message}</span>}
      </div>
    </form>
  );
}
