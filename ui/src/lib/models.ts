import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { ModelList, ModelOption } from "@/api/types";

/** The models agents can be set to: the engine's last list fetched from the gateway, else built-in. */
export function useModels() {
  return useQuery({ queryKey: ["models"], queryFn: () => getJson<ModelList>("/api/models") });
}

/** The options for one agent: the listed models, plus its current one (marked) if it is not among them. */
export function modelOptions(list: ModelList | undefined, current: string): ModelOption[] {
  const models = Array.isArray(list?.models) ? list.models : [];
  return models.some((m) => m.id === current)
    ? models
    : [...models, { id: current, label: models.length ? `${current} (not listed)` : current }];
}
