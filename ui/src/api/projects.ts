import { useQuery } from "@tanstack/react-query";
import { createContext, createElement, type ReactNode, useContext, useState } from "react";

import { getJson } from "@/api/client";
import type { Project } from "@/api/types";

type Chosen = { chosen: string | null; setChosen: (name: string) => void };

const ChosenContext = createContext<Chosen | null>(null);

/** Holds the project chosen in the header Project switcher for every page (REQ-87, ADR-22); not persisted. */
export function ChosenProjectProvider({ children }: { children: ReactNode }) {
  const [chosen, setChosen] = useState<string | null>(null);
  return createElement(ChosenContext.Provider, { value: { chosen, setChosen } }, children);
}

/** Project list plus the chosen project (the first one until the user picks another in the header). */
export function useChosenProject() {
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => getJson<Project[]>("/api/projects") });
  const context = useContext(ChosenContext);
  if (context === null) throw new Error("useChosenProject needs ChosenProjectProvider");
  const project = context.chosen ?? projects.data?.[0]?.name ?? null;
  const names = projects.data?.map((p) => p.name) ?? [];
  return { projects, names, project, setProject: context.setChosen };
}
