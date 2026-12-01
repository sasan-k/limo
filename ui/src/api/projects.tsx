import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useState, type ReactNode } from "react";

import { getJson } from "@/api/client";
import type { Project, Repo } from "@/api/types";

type Chosen = [string | null, (name: string) => void];

const ChosenProject = createContext<Chosen>([null, () => {}]);

/** Holds the project picked in the top bar, shared by every page that shows one project. */
export function ProjectProvider({ children }: { children: ReactNode }) {
  const chosen = useState<string | null>(null);
  return <ChosenProject.Provider value={chosen}>{children}</ChosenProject.Provider>;
}

/** Project list plus the chosen project (the first one until the user picks another, or once the picked
 * one is gone). */
export function useChosenProject() {
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => getJson<Project[]>("/api/projects") });
  const [chosen, setChosen] = useContext(ChosenProject);
  const names = projects.data?.map((p) => p.name) ?? [];
  const project = (chosen !== null && names.includes(chosen) ? chosen : names[0]) ?? null;
  return { projects, names, project, setProject: setChosen };
}

/** The project's repos, its first repo first. */
export function useRepos(project: string) {
  return useQuery({
    queryKey: ["repos", project],
    queryFn: () => getJson<Repo[]>(`/api/projects/${encodeURIComponent(project)}/repos`),
  });
}
