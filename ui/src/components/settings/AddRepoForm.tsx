import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PlugZap, Plus } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import type { ConnectionReport } from "@/api/types";
import { Select } from "@/components/Select";
import { ConnectionChecks } from "@/components/settings/ConnectionChecks";
import { Field } from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const HOSTS = ["github", "gitlab"];
const HOST_LABELS = { github: "GitHub", gitlab: "GitLab" };
const EMPTY = { name: "", git_url: "", host: "github" };

type Form = typeof EMPTY;

/** The host a git URL most likely lives on: GitHub when its server name says so, else GitLab (self-hosted
 * servers are almost always GitLab). Null until the URL has a server name. */
function guessHost(gitUrl: string): string | null {
  const server = /^(?:[a-z+]+:\/\/)?(?:[^@/\s]+@)?([^/:\s]+)[:/]/i.exec(gitUrl.trim())?.[1];
  if (!server) return null;
  return server.toLowerCase().includes("github") ? "github" : "gitlab";
}

function NameAndUrl(props: { form: Form; onChange: (form: Form) => void; placeholder: string }) {
  const { form, onChange: setForm } = props;
  return (
    <div className="grid gap-3 sm:grid-cols-[12rem_1fr]">
      <Field label="Name">
        <Input
          value={form.name}
          placeholder={props.placeholder}
          maxLength={40}
          pattern="[a-z0-9][a-z0-9\-]*"
          title="Lowercase letters, digits and dashes"
          onChange={(e) => setForm({ ...form, name: e.target.value })}
        />
      </Field>
      <Field label="Git URL">
        <Input
          value={form.git_url}
          placeholder={`git@github.com:acme/${props.placeholder}.git`}
          maxLength={500}
          onChange={(e) => {
            const git_url = e.target.value;
            setForm({ ...form, git_url, host: guessHost(git_url) ?? form.host });
          }}
        />
      </Field>
    </div>
  );
}

function useAddRepo(path: string, form: Form, onAdded: (name: string) => void, reset: () => void) {
  const queryClient = useQueryClient();
  const add = useMutation({
    mutationFn: () => postJson<{ name: string }>(path, form),
    onSuccess: (added) => {
      reset();
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      void queryClient.invalidateQueries({ queryKey: ["repos"] });
      onAdded(added.name);
    },
  });
  const test = useMutation({
    mutationFn: () =>
      postJson<ConnectionReport>("/api/projects/check", { git_url: form.git_url, host: form.host }),
  });
  return { add, test };
}

type Mutations = ReturnType<typeof useAddRepo>;

function Actions(props: { form: Form; setForm: (f: Form) => void; m: Mutations; label: string }) {
  const { form, setForm, m } = props;
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Select
        label="Host"
        value={form.host}
        options={HOSTS}
        labels={HOST_LABELS}
        onChange={(host) => setForm({ ...form, host })}
      />
      <Button
        type="button"
        variant="outline"
        size="sm"
        disabled={m.test.isPending || !form.git_url}
        onClick={() => {
          m.add.reset(); // an earlier Add error is about that try, not this test
          m.test.mutate();
        }}
      >
        <PlugZap aria-hidden />
        {m.test.isPending ? "Testing…" : "Test"}
      </Button>
      <Button type="submit" size="sm" disabled={m.add.isPending || !form.name || !form.git_url}>
        <Plus aria-hidden />
        {m.add.isPending ? "Cloning…" : props.label}
      </Button>
      {m.add.isError && (
        <span className="text-tone-danger-fg text-sm">
          {props.label} failed: {m.add.error.message}
        </span>
      )}
    </div>
  );
}

/** Adds a project (`kind` project) or another repo of a project from an existing git repo: Test checks the
 * URL and token first; Add clones it (this can take a while). */
export function AddRepoForm(props: {
  kind: "project" | "repo";
  path: string;
  onAdded: (name: string) => void;
}) {
  const [form, setForm] = useState(EMPTY);
  const m = useAddRepo(props.path, form, props.onAdded, () => setForm(EMPTY));
  const label = props.kind === "project" ? "Add project" : "Add repo";
  return (
    <form
      aria-label={label}
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        m.test.reset();
        m.add.mutate();
      }}
    >
      <NameAndUrl form={form} onChange={setForm} placeholder={props.kind === "project" ? "shop" : "web"} />
      <Actions form={form} setForm={setForm} m={m} label={label} />
      {m.test.data && <ConnectionChecks checks={m.test.data.checks} />}
      {m.test.isError && <p className="text-tone-danger-fg text-sm">{m.test.error.message}</p>}
    </form>
  );
}
