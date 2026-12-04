import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";

import { putJson } from "@/api/client";
import { modelOptions, useModels } from "@/lib/models";
import { cn } from "@/lib/utils";

/** An agent's model as a quiet inline dropdown; a change is saved at once and applies from its next run. */
export function ModelPicker({ agent, model }: { agent: string; model: string }) {
  const client = useQueryClient();
  const models = useModels();
  const save = useMutation({
    mutationFn: (next: string) => putJson(`/api/agents/${encodeURIComponent(agent)}/model`, { model: next }),
    onSettled: () => client.invalidateQueries({ queryKey: ["agent-cards"] }),
  });
  const value = save.isPending ? (save.variables ?? model) : model;
  return (
    <label
      className="relative inline-flex max-w-full items-center self-start"
      title="Model — applies from the next run"
    >
      <span className="sr-only">{agent} model</span>
      <select
        data-field="model"
        value={value}
        disabled={save.isPending}
        onChange={(e) => save.mutate(e.target.value)}
        className={cn(
          "text-muted-foreground hover:text-foreground hover:bg-muted focus-visible:ring-ring -ml-1 h-6 cursor-pointer appearance-none rounded-sm bg-transparent py-0 pr-5 pl-1 text-xs outline-none field-sizing-content focus-visible:ring-2",
          save.isError && "text-tone-danger-fg",
        )}
      >
        {modelOptions(models.data, model).map((m) => (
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
