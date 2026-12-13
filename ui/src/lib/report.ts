/** A stage report's `## ` sections by title (front matter and the `# ` title left out). */
export function sections(md: string): Map<string, string> {
  const out = new Map<string, string>();
  const body = md.replace(/^---\n[\s\S]*?\n---\n/, "");
  const parts = body.split(/^## +(.+)$/m);
  for (let i = 1; i < parts.length; i += 2) {
    const text = parts[i + 1]!.replace(/<!--[\s\S]*?-->/g, "").trim();
    if (text) out.set(parts[i]!.trim().toLowerCase(), text);
  }
  return out;
}

/** What a step shows from its report, in this order: [heading shown, section titles to look for]. */
const SHOWN: Record<string, Array<[string, string[]]>> = {
  build: [
    ["Why it stopped", ["stop reason"]],
    ["Quality gate", ["pre-review gate"]],
    ["What changed", ["files changed"]],
    ["Outside the plan", ["deviations"]],
  ],
  verify: [
    ["Results", ["results"]],
    ["Failures and findings", ["failures & findings", "failures and findings"]],
  ],
};

/** The parts of a build or verify report worth showing on its step, skipping empty ones and "none". */
export function reportParts(agent: string, md: string): Array<{ title: string; text: string }> {
  const found = sections(md);
  const parts: Array<{ title: string; text: string }> = [];
  for (const [title, keys] of SHOWN[agent] ?? []) {
    const text = keys.map((k) => found.get(k)).find(Boolean);
    if (text && !/^[-*]?\s*none\.?$/i.test(text)) parts.push({ title, text });
  }
  return parts;
}
