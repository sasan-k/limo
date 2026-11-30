import { useEffect, useState } from "react";

/** Board filter: one requirement (null = All) and a search text. */
export type BoardFilter = { requirement: string | null; text: string };
type Stored = BoardFilter & { project: string | null };

const KEY = "limo-board-filter";
export const TEXT_MAX_LENGTH = 200;
export const EMPTY_FILTER: BoardFilter = { requirement: null, text: "" };

function stringOr<T>(value: unknown, fallback: T): string | T {
  return typeof value === "string" ? value : fallback;
}

/** Stored filter; anything missing or malformed gives the empty filter. */
function readStored(): Stored {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Record<string, unknown> | null;
    return {
      project: stringOr(raw?.project, null),
      requirement: stringOr(raw?.requirement, null),
      text: stringOr(raw?.text, "").slice(0, TEXT_MAX_LENGTH),
    };
  } catch {
    return { project: null, ...EMPTY_FILTER };
  }
}

/** Filter of the current project, remembered across reloads; a different project starts empty (REQ-95, REQ-96). */
export function useBoardFilter(project: string | null) {
  const [stored, setStored] = useState<Stored>(readStored);
  if (project !== null && stored.project !== project) setStored({ project, ...EMPTY_FILTER });
  useEffect(() => {
    localStorage.setItem(KEY, JSON.stringify(stored));
  }, [stored]);
  const filter: BoardFilter =
    stored.project === project ? { requirement: stored.requirement, text: stored.text } : EMPTY_FILTER;
  const setFilter = (next: BoardFilter) => setStored({ project, ...next });
  return { filter, setFilter, clear: () => setFilter(EMPTY_FILTER) };
}
