import { useChosenProject } from "@/api/projects";
import { Select } from "@/components/Select";

/** Header Project switcher: chooses the current project for every page (REQ-87). */
export function ProjectSwitcher() {
  const { names, project, setProject } = useChosenProject();
  if (project === null) return null;
  return <Select label="Project" value={project} options={names} onChange={setProject} />;
}
