import { PageHeader } from "@/components/PageHeader";
import { AgentCliSettings } from "@/components/settings/AgentCliSettings";
import { AgentSettings } from "@/components/settings/AgentSettings";
import { BudgetSettings } from "@/components/settings/BudgetSettings";
import { EngineSettings } from "@/components/settings/EngineSettings";
import { ProjectSettings } from "@/components/settings/ProjectSettings";
import { PAGE_ICON } from "@/lib/icons";

/** Every setting in one place: projects and their repos, agent models, budgets, and the engine's own. */
export function SettingsPage() {
  return (
    <>
      <PageHeader
        icon={PAGE_ICON.Settings}
        title="Settings"
        description="Projects and their repos, agent models, budgets and the engine."
      />
      <div className="flex max-w-3xl flex-col gap-6">
        <ProjectSettings />
        <AgentSettings />
        <AgentCliSettings />
        <BudgetSettings />
        <EngineSettings />
      </div>
    </>
  );
}
