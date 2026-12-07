import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { useState } from "react";

import { getJson, putJson } from "@/api/client";
import { repoPath } from "@/components/settings/ConnectionChecks";
import { Field } from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

/** A list setting of a repo, edited as one line of text. */
type ListSetting = {
  key: "reviewers" | "labels";
  label: string;
  placeholder: string;
  help: string;
  /** The typed text → the list sent. */
  parse: (text: string) => string[];
  /** The saved list → the text shown. */
  format: (items: string[]) => string;
};

/** "@a, b c" → ["a", "b", "c"]: logins split on commas and spaces. */
const REVIEWERS: ListSetting = {
  key: "reviewers",
  label: "Reviewers",
  placeholder: "@proxima, @sam",
  help: "Asked to review and approve whenever Limo asks for a review on this repo's MRs, along with whoever commented. Empty: only the commenters.",
  parse: (text) =>
    text
      .split(/[\s,]+/)
      .map((l) => l.replace(/^@/, ""))
      .filter((l) => l !== ""),
  format: (items) => items.map((r) => `@${r}`).join(", "),
};

/** "team::authz, needs review" → ["team::authz", "needs review"]: labels split on commas only (they may
 * hold spaces). */
const LABELS: ListSetting = {
  key: "labels",
  label: "MR labels",
  placeholder: "team::authz, limo",
  help: "Put on every MR Limo opens in this repo. Limo also assigns each new MR to you (the signed-in user) and titles it type(scope): title.",
  parse: (text) =>
    text
      .split(",")
      .map((l) => l.trim())
      .filter((l) => l !== ""),
  format: (items) => items.join(", "),
};

/** Who is asked to review and approve this repo's MRs whenever Limo asks for a review, along with whoever
 * commented. Empty: only the commenters. */
export function ReviewersForm(props: { project: string; repo: string }) {
  return <RepoListForm {...props} setting={REVIEWERS} />;
}

/** The labels put on every MR Limo opens in this repo. */
export function LabelsForm(props: { project: string; repo: string }) {
  return <RepoListForm {...props} setting={LABELS} />;
}

function RepoListForm({ project, repo, setting }: { project: string; repo: string; setting: ListSetting }) {
  const path = repoPath(project, repo, setting.key);
  const queryKey = [setting.key, project, repo];
  const current = useQuery({ queryKey, queryFn: () => getJson<Record<string, string[]>>(path) });
  if (current.isError) return <p className="text-tone-danger-fg text-sm">{current.error.message}</p>;
  if (!current.data) return null;
  const text = setting.format(current.data[setting.key] ?? []);
  return <ListFields key={text} path={path} queryKey={queryKey} saved={text} setting={setting} />;
}

function ListFields(props: { path: string; queryKey: string[]; saved: string; setting: ListSetting }) {
  const { setting } = props;
  const queryClient = useQueryClient();
  const [text, setText] = useState(props.saved);
  const save = useMutation({
    mutationFn: (items: string[]) => putJson<Record<string, string[]>>(props.path, { [setting.key]: items }),
    onSuccess: (saved) => queryClient.setQueryData(props.queryKey, saved),
  });
  return (
    <form
      aria-label={setting.label}
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate(setting.parse(text));
      }}
    >
      <div className="flex flex-wrap items-end gap-2">
        <div className="w-80">
          <Field label={setting.label}>
            <Input value={text} placeholder={setting.placeholder} onChange={(e) => setText(e.target.value)} />
          </Field>
        </div>
        <Button
          type="submit"
          size="sm"
          variant="outline"
          disabled={save.isPending || text.trim() === props.saved}
        >
          <Save aria-hidden />
          Save {setting.label.toLowerCase()}
        </Button>
      </div>
      <p className="text-muted-foreground text-xs">{setting.help}</p>
      {save.isError && <p className="text-tone-danger-fg text-sm">{save.error.message}</p>}
    </form>
  );
}
