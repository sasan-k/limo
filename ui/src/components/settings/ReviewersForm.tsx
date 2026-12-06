import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { useState } from "react";

import { getJson, putJson } from "@/api/client";
import type { Reviewers } from "@/api/types";
import { repoPath } from "@/components/settings/ConnectionChecks";
import { Field } from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

/** "@a, b c" → ["a", "b", "c"]: logins split on commas and spaces. */
function logins(text: string): string[] {
  return text
    .split(/[\s,]+/)
    .map((l) => l.replace(/^@/, ""))
    .filter((l) => l !== "");
}

/** Who is asked to review and approve this repo's MRs whenever Limo asks for a review, along with whoever
 * commented. Empty: only the commenters. */
export function ReviewersForm({ project, repo }: { project: string; repo: string }) {
  const path = repoPath(project, repo, "reviewers");
  const queryKey = ["reviewers", project, repo];
  const current = useQuery({ queryKey, queryFn: () => getJson<Reviewers>(path) });
  if (current.isError) return <p className="text-tone-danger-fg text-sm">{current.error.message}</p>;
  if (!current.data) return null;
  const text = current.data.reviewers.map((r) => `@${r}`).join(", ");
  return <ReviewerFields key={text} path={path} queryKey={queryKey} saved={text} />;
}

function ReviewerFields(props: { path: string; queryKey: string[]; saved: string }) {
  const queryClient = useQueryClient();
  const [text, setText] = useState(props.saved);
  const save = useMutation({
    mutationFn: (reviewers: string[]) => putJson<Reviewers>(props.path, { reviewers }),
    onSuccess: (saved) => queryClient.setQueryData(props.queryKey, saved),
  });
  return (
    <form
      aria-label="Reviewers"
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate(logins(text));
      }}
    >
      <div className="flex flex-wrap items-end gap-2">
        <div className="w-80">
          <Field label="Reviewers">
            <Input value={text} placeholder="@proxima, @sam" onChange={(e) => setText(e.target.value)} />
          </Field>
        </div>
        <Button
          type="submit"
          size="sm"
          variant="outline"
          disabled={save.isPending || text.trim() === props.saved}
        >
          <Save aria-hidden />
          Save reviewers
        </Button>
      </div>
      <p className="text-muted-foreground text-xs">
        Asked to review and approve whenever Limo asks for a review on this repo&apos;s MRs, along with
        whoever commented. Empty: only the commenters.
      </p>
      {save.isError && <p className="text-tone-danger-fg text-sm">{save.error.message}</p>}
    </form>
  );
}
