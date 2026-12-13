import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";

import { deleteResource, putJson } from "@/api/client";
import type { BuildModel } from "@/api/types";
import { modelOptions, useModels } from "@/lib/models";
import { cn } from "@/lib/utils";

const SOURCE: Record<BuildModel["source"], string> = {
  plan: "picked by plan",
  user: "set by you",
  resolver: "picked by resolver",
  agent: "build agent's model",
};

/** Who picked the ticket's build model: the plan (and the complexity it judged), a human, the resolver (and
 * why), or Settings. */
function sourceText(value: BuildModel): string {
  if (value.source === "resolver" && value.reason) return `${SOURCE.resolver}: ${value.reason}`;
  const complexity = value.complexity ? ` · ${value.complexity} complexity` : "";
  return `${SOURCE[value.source]}${complexity}`;
}

type Save = { pending: boolean; failed: boolean; set: (next: string | null) => void };

function useSave(project: string, ticket: string): Save {
  const client = useQueryClient();
  const url = `/api/projects/${encodeURIComponent(project)}/tickets/${encodeURIComponent(ticket)}/build-model`;
  const save = useMutation({
    mutationFn: (next: string | null) =>
      next === null ? deleteResource(url) : putJson(url, { model: next }),
    onSettled: () => client.invalidateQueries({ queryKey: ["board", project, "ticket", ticket] }),
  });
  return { pending: save.isPending, failed: save.isError, set: (next) => save.mutate(next) };
}

function Select({ value, save }: { value: string; save: Save }) {
  const models = useModels();
  return (
    <label
      className="relative inline-flex items-center"
      title="Build model — applies from the next build run"
    >
      <span className="sr-only">build model</span>
      <select
        data-field="build-model"
        value={value}
        disabled={save.pending}
        onChange={(e) => save.set(e.target.value)}
        className={cn(
          "bg-muted hover:bg-accent focus-visible:ring-ring h-6 cursor-pointer appearance-none rounded-md py-0 pr-5 pl-1.5 font-mono text-xs outline-none field-sizing-content focus-visible:ring-2",
          save.failed && "text-tone-danger-fg",
        )}
      >
        {modelOptions(models.data, value).map((m) => (
          <option key={m.id} value={m.id}>
            {m.label}
          </option>
        ))}
      </select>
      <ChevronDown
        aria-hidden
        className="text-muted-foreground pointer-events-none absolute right-1 size-3"
      />
    </label>
  );
}

/** The model a ticket builds with: the plan's pick by complexity until a human (here) or the resolver picks
 * another; "Use plan's pick" drops that choice. Applies from the ticket's next build run. */
export function BuildModelPicker(props: { project: string; ticket: string; value: BuildModel }) {
  const { value } = props;
  const save = useSave(props.project, props.ticket);
  return (
    <span className="flex flex-wrap items-center gap-2">
      <Select value={value.model} save={save} />
      <span className="text-muted-foreground text-xs" data-field="build-model-source">
        {sourceText(value)}
      </span>
      {(value.source === "user" || value.source === "resolver") && value.plan_model && (
        <button
          type="button"
          disabled={save.pending}
          onClick={() => save.set(null)}
          className="text-muted-foreground hover:text-foreground text-xs underline-offset-2 hover:underline"
        >
          Use plan's pick
        </button>
      )}
    </span>
  );
}
