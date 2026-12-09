import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleDot, Save } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import type { Requirement } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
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

function useImportIssue(project: string, issue: string, onSaved: (id: string) => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      postJson<Requirement>(`/api/projects/${encodeURIComponent(project)}/requirements/import`, { issue }),
    onSuccess: (saved) => {
      void queryClient.invalidateQueries({ queryKey: ["requirements"] });
      onSaved(saved.id);
    },
  });
}

/** Import issue: an issue of the project's repo (number or URL) becomes a new requirement document. */
function ImportIssueForm({ project, onSaved }: { project: string; onSaved: (id: string) => void }) {
  const [issue, setIssue] = useState("");
  const save = useImportIssue(project, issue, (id) => {
    setIssue("");
    onSaved(id);
  });
  return (
    <form
      className="flex flex-col gap-3 border-t border-border pt-5"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <div className="flex flex-col gap-1">
        <h2 className="text-base font-semibold">Or import an issue</h2>
        <p className="text-muted-foreground text-sm">
          The issue becomes one ticket, as written: spec adds only what it lacks and puts it on the board,
          ready for Plan. The ticket works on this issue.
        </p>
      </div>
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        Issue
        <Input
          placeholder="#123 or the issue's URL"
          value={issue}
          maxLength={500}
          onChange={(e) => setIssue(e.target.value)}
        />
      </label>
      <div className="flex items-center gap-3">
        <Button type="submit" size="sm" disabled={save.isPending || issue.trim() === ""}>
          <CircleDot aria-hidden />
          Import issue
        </Button>
        {save.isError && <span className="text-tone-danger-fg text-sm">{save.error.message}</span>}
      </div>
    </form>
  );
}

/** Paste new requirements, changes or bugs; saving makes a new requirement document with status new. */
export function IntakeForm({ project, onSaved }: { project: string; onSaved: (id: string) => void }) {
  const [body, setBody] = useState("");
  const save = useSaveRequirement(project, body, (id) => {
    setBody("");
    onSaved(id);
  });
  return (
    <div className="flex flex-col gap-5">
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
      <ImportIssueForm project={project} onSaved={onSaved} />
    </div>
  );
}
