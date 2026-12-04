import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save, Undo2 } from "lucide-react";
import { useState } from "react";

import { getJson, putJson } from "@/api/client";
import type { CommitAuthor } from "@/api/types";
import { repoPath } from "@/components/settings/ConnectionChecks";
import { Field } from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const SOURCE: Record<CommitAuthor["scope"], string> = {
  repo: "Set for this repo.",
  user: "From your git config. Save to set one for this repo only.",
  none: "Not set: Limo commits as Limo <limo@localhost>, and a host that checks authors refuses the push.",
};

/** Who Limo's commits in this repo (and its ticket worktrees) are by. A host may refuse a push whose author
 * is not a member, so this is a real account's name and email. */
export function CommitAuthorForm({ project, repo }: { project: string; repo: string }) {
  const path = repoPath(project, repo, "commit-author");
  const queryKey = ["commit-author", project, repo];
  const author = useQuery({ queryKey, queryFn: () => getJson<CommitAuthor>(path) });
  if (author.isError) return <p className="text-tone-danger-fg text-sm">{author.error.message}</p>;
  if (!author.data) return null;
  const { name, email, scope } = author.data;
  return (
    <AuthorFields key={`${scope}-${name}-${email}`} path={path} queryKey={queryKey} current={author.data} />
  );
}

const CLEAR = { name: "", email: "" };

function AuthorInputs(props: {
  name: string;
  email: string;
  setName: (name: string) => void;
  setEmail: (email: string) => void;
}) {
  return (
    <>
      <div className="w-48">
        <Field label="Commit author name">
          <Input value={props.name} maxLength={100} onChange={(e) => props.setName(e.target.value)} />
        </Field>
      </div>
      <div className="w-60">
        <Field label="Commit author email">
          <Input
            type="email"
            value={props.email}
            maxLength={200}
            onChange={(e) => props.setEmail(e.target.value.trim())}
          />
        </Field>
      </div>
    </>
  );
}

function ClearButton({ disabled, onClick }: { disabled: boolean; onClick: () => void }) {
  return (
    <Button type="button" size="sm" variant="ghost" disabled={disabled} onClick={onClick}>
      <Undo2 aria-hidden />
      Use my git config
    </Button>
  );
}

function AuthorFields(props: { path: string; queryKey: string[]; current: CommitAuthor }) {
  const { path, queryKey, current } = props;
  const queryClient = useQueryClient();
  const [name, setName] = useState(current.name);
  const [email, setEmail] = useState(current.email);
  const save = useMutation({
    mutationFn: (body: { name: string; email: string }) => putJson<CommitAuthor>(path, body),
    onSuccess: (saved) => queryClient.setQueryData(queryKey, saved),
  });
  const filled = name.trim() !== "" && email !== "";
  const unchanged = current.scope === "repo" && name.trim() === current.name && email === current.email;
  return (
    <form
      aria-label="Commit author"
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate({ name: name.trim(), email });
      }}
    >
      <div className="flex flex-wrap items-end gap-2">
        <AuthorInputs name={name} email={email} setName={setName} setEmail={setEmail} />
        <Button type="submit" size="sm" variant="outline" disabled={save.isPending || !filled || unchanged}>
          <Save aria-hidden />
          Save author
        </Button>
        {current.scope === "repo" && (
          <ClearButton disabled={save.isPending} onClick={() => save.mutate(CLEAR)} />
        )}
      </div>
      <p className="text-muted-foreground text-xs">
        Limo&apos;s commits and pushes in this repo carry this author. {SOURCE[current.scope]}
      </p>
      {save.isError && <p className="text-tone-danger-fg text-sm">{save.error.message}</p>}
    </form>
  );
}
