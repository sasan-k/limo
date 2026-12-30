/** Identity colors (ui.md › Identity hues): one of eight hues per agent and per requirement document,
 * so the same thing has the same color everywhere. Status meaning stays with the tones in status.ts. */
export type Hue = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8;

/** Soft chip / icon tile: hue bg + fg (classes spelled out so Tailwind keeps them). */
export const HUE_SOFT: Record<Hue, string> = {
  1: "bg-hue-1-bg text-hue-1-fg",
  2: "bg-hue-2-bg text-hue-2-fg",
  3: "bg-hue-3-bg text-hue-3-fg",
  4: "bg-hue-4-bg text-hue-4-fg",
  5: "bg-hue-5-bg text-hue-5-fg",
  6: "bg-hue-6-bg text-hue-6-fg",
  7: "bg-hue-7-bg text-hue-7-fg",
  8: "bg-hue-8-bg text-hue-8-fg",
};

/** Hue text only, for icons next to plain text. */
export const HUE_TEXT: Record<Hue, string> = {
  1: "text-hue-1-fg",
  2: "text-hue-2-fg",
  3: "text-hue-3-fg",
  4: "text-hue-4-fg",
  5: "text-hue-5-fg",
  6: "text-hue-6-fg",
  7: "text-hue-7-fg",
  8: "text-hue-8-fg",
};

/** Hue border, for a card drawn in its agent's color. */
export const HUE_BORDER: Record<Hue, string> = {
  1: "border-hue-1-border",
  2: "border-hue-2-border",
  3: "border-hue-3-border",
  4: "border-hue-4-border",
  5: "border-hue-5-border",
  6: "border-hue-6-border",
  7: "border-hue-7-border",
  8: "border-hue-8-border",
};

/** Solid hue for a card's top bar. */
export const HUE_SOLID: Record<Hue, string> = {
  1: "bg-hue-1-solid",
  2: "bg-hue-2-solid",
  3: "bg-hue-3-solid",
  4: "bg-hue-4-solid",
  5: "bg-hue-5-solid",
  6: "bg-hue-6-solid",
  7: "bg-hue-7-solid",
  8: "bg-hue-8-solid",
};

const AGENT_HUE: Record<string, Hue> = {
  architecture: 1,
  spec: 2,
  plan: 3,
  build: 4,
  verify: 5,
  close: 8,
  resolver: 6,
  guide: 7,
  auditor: 8,
  troubleshooter: 6,
  triage: 6,
  qa: 7,
  docs: 2,
};

/** An agent's hue; an unknown agent gets hue 7. */
export function agentHue(agent: string): Hue {
  return AGENT_HUE[agent] ?? 7;
}

/** A requirement document's hue, from its number (RQ-1 → 1 … RQ-9 → 1 again); no number → hue 7. */
export function requirementHue(requirement: string): Hue {
  const n = Number(/\d+/.exec(requirement)?.[0]);
  return Number.isFinite(n) && n > 0 ? ((((n - 1) % 8) + 1) as Hue) : 7;
}

/** The soft hue shown only while the card's group is hovered (idle agent tiles). */
export const HUE_SOFT_ON_HOVER: Record<Hue, string> = {
  1: "group-hover:bg-hue-1-bg group-hover:text-hue-1-fg",
  2: "group-hover:bg-hue-2-bg group-hover:text-hue-2-fg",
  3: "group-hover:bg-hue-3-bg group-hover:text-hue-3-fg",
  4: "group-hover:bg-hue-4-bg group-hover:text-hue-4-fg",
  5: "group-hover:bg-hue-5-bg group-hover:text-hue-5-fg",
  6: "group-hover:bg-hue-6-bg group-hover:text-hue-6-fg",
  7: "group-hover:bg-hue-7-bg group-hover:text-hue-7-fg",
  8: "group-hover:bg-hue-8-bg group-hover:text-hue-8-fg",
};

/** One hue per page: its nav icon is drawn in it. */
export const PAGE_HUE: Record<string, Hue> = {
  Home: 1,
  Agents: 1,
  Plan: 3,
  Architecture: 5,
  Board: 4,
  Inbox: 7,
  Prompts: 2,
  Cost: 8,
  Resolver: 6,
  Settings: 6,
};
