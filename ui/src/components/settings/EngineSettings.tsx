import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { EngineSettings as EngineSettingsData } from "@/api/types";
import { ErrorNote, Loading } from "@/components/Notice";
import { Fact, SettingsSection } from "@/components/settings/SettingsSection";

function isSet(value: boolean): string {
  return value ? "set" : "not set";
}

const GITLAB_AUTH: Record<EngineSettingsData["gitlab_auth"], string> = {
  token: "GITLAB_TOKEN",
  glab: "glab CLI (every GitLab call runs glab api)",
  none: "not set (install glab and run glab auth login, or set GITLAB_TOKEN)",
};

/** Read-only engine settings from `.env` / `LIMO_*`; tokens show only whether they are set. */
export function EngineSettings() {
  const engine = useQuery({
    queryKey: ["engine-settings"],
    queryFn: () => getJson<EngineSettingsData>("/api/engine-settings"),
  });
  return (
    <SettingsSection
      title="Engine"
      description="From .env (LIMO_* variables). Change them there and restart the engine."
    >
      {engine.isPending && <Loading label="Loading engine settings" />}
      {engine.isError && (
        <ErrorNote message="Could not load engine settings." onRetry={() => void engine.refetch()} />
      )}
      {engine.isSuccess && (
        <dl>
          <Fact label="GITHUB_TOKEN" value={isSet(engine.data.github_token_set)} />
          <Fact label="GitLab" value={GITLAB_AUTH[engine.data.gitlab_auth]} />
          <Fact label="ANTHROPIC_API_KEY" value={isSet(engine.data.anthropic_key_set)} />
          <Fact label="Agent backend" value={engine.data.agent_backend} />
          <Fact label="Agent runs at once" value={engine.data.max_concurrent_tickets} />
          <Fact label="Active tickets before a re-plan waits" value={engine.data.max_active_tickets} />
          <Fact label="Max turns per run" value={engine.data.max_turns} />
          <Fact label="Run timeout" value={`${engine.data.run_timeout_s} s`} />
          <Fact label="Command timeout" value={`${engine.data.command_timeout_s} s`} />
          <Fact label="Data directory" value={engine.data.data_dir} />
        </dl>
      )}
    </SettingsSection>
  );
}
