/** `/api/projects/<project>/architecture[/<kind>]`, with `params` as an encoded query string. */
export function architectureUrl(project: string, kind = "", params: Record<string, string> = {}): string {
  const base = `/api/projects/${encodeURIComponent(project)}/architecture${kind ? `/${kind}` : ""}`;
  const query = new URLSearchParams(params).toString();
  return query ? `${base}?${query}` : base;
}
