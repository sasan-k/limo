import type { TokenAudit } from "@/api/types";

export const CELL = "px-2 py-1.5 text-left font-normal";
export const NUM = `${CELL} text-right font-mono tabular-nums`;

/** All tokens of a count: input, output, cache read and cache write. */
export function total(t: TokenAudit["totals"]): number {
  return t.input + t.output + t.cache_read + t.cache_write;
}

/** "read_file ×3, grep ×1" */
export function toolList(tools: { tool: string; calls: number }[]): string {
  return tools.map((s) => `${s.tool} ×${s.calls}`).join(", ") || "none";
}
