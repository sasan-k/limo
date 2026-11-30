import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { Board } from "@/api/types";
import type { BoardFilter } from "@/lib/boardFilter";

/** Board URL; `requirement` only when chosen, `text` only when not blank (api.md › board). */
export function boardPath(project: string, filter: BoardFilter): string {
  const params = new URLSearchParams();
  if (filter.requirement !== null) params.set("requirement", filter.requirement);
  const text = filter.text.trim();
  if (text) params.set("text", text);
  const query = params.toString();
  return `/api/projects/${encodeURIComponent(project)}/board${query ? `?${query}` : ""}`;
}

/** Filtered board of one project; keeps the previous board of the same project while a new filter loads. */
export function useBoard(project: string | null, filter: BoardFilter) {
  const path = boardPath(project ?? "", filter);
  return useQuery({
    queryKey: ["board", path],
    queryFn: () => getJson<Board>(path),
    enabled: project !== null,
    placeholderData: (previous: Board | undefined) => (previous?.project === project ? previous : undefined),
  });
}
