import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";

import { postJson } from "@/api/client";
import type { Project } from "@/api/types";
import { Select } from "@/components/Select";
import { Field } from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const HOSTS = ["github", "gitlab"];
const HOST_LABELS = { github: "GitHub", gitlab: "GitLab" };
const EMPTY = { name: "", git_url: "", host: "github" };

type Form = typeof EMPTY;

function NameAndUrl({ form, onChange: setForm }: { form: Form; onChange: (form: Form) => void }) {
  return (
    <div className="grid gap-3 sm:grid-cols-[12rem_1fr]">
      <Field label="Name">
        <Input
          value={form.name}
          placeholder="shop"
          maxLength={40}
          pattern="[a-z0-9][a-z0-9\-]*"
          title="Lowercase letters, digits and dashes"
          onChange={(e) => setForm({ ...form, name: e.target.value })}
        />
      </Field>
      <Field label="Git URL">
        <Input
          value={form.git_url}
          placeholder="git@github.com:acme/shop.git"
          maxLength={500}
          onChange={(e) => setForm({ ...form, git_url: e.target.value })}
        />
      </Field>
    </div>
  );
}

/** Adds a project from an existing repo: the engine clones it into its workspace (this can take a while). */
export function AddProjectForm({ onAdded }: { onAdded: (name: string) => void }) {
  const queryClient = useQueryClient();
  const [form, setForm] = useState(EMPTY);
  const add = useMutation({
    mutationFn: () => postJson<Project>("/api/projects", form),
    onSuccess: (project) => {
      setForm(EMPTY);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      onAdded(project.name);
    },
  });
  return (
    <form
      aria-label="Add project"
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate();
      }}
    >
      <NameAndUrl form={form} onChange={setForm} />
      <div className="flex flex-wrap items-center gap-3">
        <Select
          label="Host"
          value={form.host}
          options={HOSTS}
          labels={HOST_LABELS}
          onChange={(host) => setForm({ ...form, host })}
        />
        <Button type="submit" size="sm" disabled={add.isPending || !form.name || !form.git_url}>
          <Plus aria-hidden />
          {add.isPending ? "Cloning…" : "Add project"}
        </Button>
        {add.isError && <span className="text-tone-danger-fg text-sm">{add.error.message}</span>}
      </div>
    </form>
  );
}
