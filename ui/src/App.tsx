import { cn } from "@/lib/utils";
import { FolderGit2 } from "lucide-react";
import { useState, type ComponentType } from "react";

import { useLiveEvents } from "@/api/events";
import { ProjectProvider, useChosenProject } from "@/api/projects";
import { ApprovalModeSwitch } from "@/components/ApprovalModeSwitch";
import { RunnerSwitch } from "@/components/RunnerSwitch";
import { Select } from "@/components/Select";
import { Sidebar } from "@/components/Sidebar";
import { ThemeToggle } from "@/components/ThemeToggle";
import { WorkingBadge } from "@/components/WorkingBadge";
import { PAGE_ICON } from "@/lib/icons";
import { AgentsPage } from "@/pages/AgentsPage";
import { ArchitecturePage } from "@/pages/ArchitecturePage";
import { BoardPage } from "@/pages/BoardPage";
import { CostPage } from "@/pages/CostPage";
import { HomePage, type Go } from "@/pages/HomePage";
import { InboxPage } from "@/pages/InboxPage";
import { PlanPage } from "@/pages/PlanPage";
import { PromptsPage } from "@/pages/PromptsPage";
import { ResolverPage } from "@/pages/ResolverPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { TokensPage } from "@/pages/TokensPage";

const PAGES = {
  Board: BoardPage,
  Home: HomePage,
  Agents: AgentsPage,
  Plan: PlanPage,
  Architecture: ArchitecturePage,
  Inbox: InboxPage,
  Prompts: PromptsPage,
  Cost: CostPage,
  Tokens: TokensPage,
  Resolver: ResolverPage,
  Settings: SettingsPage,
};
type PageName = keyof typeof PAGES;

/** Pages that show one project; the top bar offers the project picker only on these. */
const PROJECT_PAGES: PageName[] = [
  "Home",
  "Plan",
  "Architecture",
  "Board",
  "Cost",
  "Tokens",
  "Resolver",
  "Settings",
];

function ProjectPicker() {
  const { names, project, setProject } = useChosenProject();
  if (project === null) return null;
  return (
    <Select
      label="Project"
      hideLabel
      icon={FolderGit2}
      value={project}
      options={names}
      onChange={setProject}
    />
  );
}

function TopBar({ page, go }: { page: PageName; go: (page: PageName) => void }) {
  return (
    <header className="bg-background/40 sticky top-0 z-[5] flex h-14 items-center justify-between gap-4 px-6 backdrop-blur">
      <div>{PROJECT_PAGES.includes(page) && <ProjectPicker />}</div>
      <div className="flex items-center gap-2">
        <WorkingBadge onOpen={() => go("Agents")} />
        <div role="group" aria-label="Runner controls" className="flex items-center gap-2">
          <RunnerSwitch />
          <ApprovalModeSwitch />
        </div>
        <ThemeToggle />
      </div>
    </header>
  );
}

export function App() {
  useLiveEvents();
  const [page, setPage] = useState<PageName>("Board");
  const Page: ComponentType<{ go: Go }> = PAGES[page];
  return (
    <ProjectProvider>
      <div className="bg-background text-foreground flex min-h-screen bg-(image:--app-bg) bg-fixed">
        <Sidebar pages={PAGE_ICON} page={page} onSelect={setPage} />
        <div className="flex min-w-0 flex-1 flex-col">
          <TopBar page={page} go={setPage} />
          <main
            className={cn(
              "flex w-full min-w-0 flex-1 flex-col gap-6 p-6",
              page !== "Board" && "mx-auto max-w-[75rem]",
            )}
          >
            <Page go={(name) => setPage(name as PageName)} />
          </main>
        </div>
      </div>
    </ProjectProvider>
  );
}
