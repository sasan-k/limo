import { createContext, useContext } from "react";

/** The repo the Architecture page shows (null: the project's first repo). */
export const ArchitectureRepo = createContext<string | null>(null);

/** `/api/projects/<project>/architecture[/<kind>]`, with `params` as an encoded query string. */
export function architectureUrl(project: string, kind = "", params: Record<string, string> = {}): string {
  const base = `/api/projects/${encodeURIComponent(project)}/architecture${kind ? `/${kind}` : ""}`;
  const query = new URLSearchParams(params).toString();
  return query ? `${base}?${query}` : base;
}

/** URLs of the chosen repo's architecture endpoints, plus that repo for query keys. */
export function useArchitectureUrl(project: string) {
  const repo = useContext(ArchitectureRepo);
  const url = (kind = "", params: Record<string, string> = {}) =>
    architectureUrl(project, kind, repo ? { ...params, repo } : params);
  return { url, repo };
}
