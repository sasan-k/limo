import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { useState } from "react";

import { putJson } from "@/api/client";
import type { Repo } from "@/api/types";
import { repoPath } from "@/components/settings/ConnectionChecks";
import { Field } from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

/** Changes the branch tickets start from and merge requests target; origin must already have it. */
export function DefaultBranchForm(props: { project: string; repo: string; current: string }) {
  const { project, repo, current } = props;
  const queryClient = useQueryClient();
  const [branch, setBranch] = useState(current);
  const save = useMutation({
    mutationFn: () => putJson<Repo>(repoPath(project, repo, "default-branch"), { branch }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["repos", project] });
    },
  });
  const unchanged = branch.trim() === current;
  return (
    <form
      aria-label="Default branch"
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <div className="flex flex-wrap items-end gap-2">
        <div className="w-60">
          <Field label="Default branch">
            <Input value={branch} maxLength={100} onChange={(e) => setBranch(e.target.value.trim())} />
          </Field>
        </div>
        <Button type="submit" size="sm" variant="outline" disabled={save.isPending || unchanged || !branch}>
          <Save aria-hidden />
          Save branch
        </Button>
      </div>
      <p className="text-muted-foreground text-xs">
        New tickets start from this branch and their merge requests target it.
      </p>
      {save.isError && <p className="text-tone-danger-fg text-sm">{save.error.message}</p>}
    </form>
  );
}
