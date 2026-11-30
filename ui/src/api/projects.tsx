import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useState, type ReactNode } from "react";

import { getJson } from "@/api/client";
import type { Project } from "@/api/types";

type Chosen = [string | null, (name: string) => void];

const ChosenProject = createContext<Chosen>([null, () => {}]);

/** Holds the project picked in the top bar, shared by every page that shows one project. */
export function ProjectProvider({ children }: { children: ReactNode }) {
  const chosen = useState<string | null>(null);
  return <ChosenProject.Provider value={chosen}>{children}</ChosenProject.Provider>;
}

/** Project list plus the chosen project (the first one until the user picks another). */
export function useChosenProject() {
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => getJson<Project[]>("/api/projects") });
  const [chosen, setChosen] = useContext(ChosenProject);
  const project = chosen ?? projects.data?.[0]?.name ?? null;
  const names = projects.data?.map((p) => p.name) ?? [];
  return { projects, names, project, setProject: setChosen };
}
