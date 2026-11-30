/** Models an agent can be switched to from its card (newest Claude family first). */
export const MODEL_OPTIONS: { id: string; label: string }[] = [
  { id: "claude-opus-5-5", label: "Opus 5.5" },
  { id: "claude-sonnet-5-5", label: "Sonnet 5.5" },
  { id: "claude-haiku-5-5", label: "Haiku 5.5" },
  { id: "claude-fable-5-2", label: "Fable 5.2" },
];

/** The options for one agent: the known models, plus its current one if it is not among them. */
export function modelOptions(current: string): { id: string; label: string }[] {
  return MODEL_OPTIONS.some((m) => m.id === current)
    ? MODEL_OPTIONS
    : [...MODEL_OPTIONS, { id: current, label: current }];
}
