import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getJson, putJson } from "@/api/client";
import type { AgentCliView } from "@/api/types";
import { ErrorNote, Loading } from "@/components/Notice";
import { Select } from "@/components/Select";
import { SettingsSection } from "@/components/settings/SettingsSection";

const PATH = "/api/agent-cli";
const CLI_LABELS: Record<AgentCliView["cli"], string> = { claude: "Claude Code" };
const AUTH_LABELS: Record<AgentCliView["auth"], string> = {
  login: "Claude login",
  api_key: "ANTHROPIC_API_KEY",
};
const AUTH_HINT: Record<AgentCliView["auth"], string> = {
  login: "Your Claude login: ~/.claude, or CLAUDE_CODE_OAUTH_TOKEN (claude setup-token) in the engine's env.",
  api_key:
    "ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN (engine env or ~/.claude/settings.json env); runs are billed to that account. A gateway's ANTHROPIC_BASE_URL is used too.",
};

/** The CLI agents run in and how it signs in (ADR-23); saved at once, used from the next run. */
export function AgentCliSettings() {
  const state = useQuery({ queryKey: ["agent-cli"], queryFn: () => getJson<AgentCliView>(PATH) });
  return (
    <SettingsSection
      title="Agent CLI"
      description="The CLI each agent run starts and how it signs in, from the next run."
    >
      {state.isPending && <Loading label="Loading agent CLI" />}
      {state.isError && (
        <ErrorNote message="Could not load the agent CLI." onRetry={() => void state.refetch()} />
      )}
      {state.isSuccess && <AgentCliForm current={state.data} />}
    </SettingsSection>
  );
}

function AgentCliForm({ current }: { current: AgentCliView }) {
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: (auth: AgentCliView["auth"]) => putJson<AgentCliView>(PATH, { cli: "claude", auth }),
    onSuccess: (data) => client.setQueryData(["agent-cli"], data),
  });
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-4">
        <Select
          label="CLI"
          value={current.cli}
          options={["claude"]}
          labels={CLI_LABELS}
          onChange={() => {}}
        />
        <Select
          label="Authentication"
          value={save.isPending ? (save.variables ?? current.auth) : current.auth}
          options={["login", "api_key"]}
          labels={AUTH_LABELS}
          onChange={(v) => save.mutate(v as AgentCliView["auth"])}
        />
      </div>
      <p className="text-muted-foreground text-xs">{AUTH_HINT[current.auth]}</p>
      {!current.api_key_set && (
        <p className="text-muted-foreground text-xs">
          ANTHROPIC_API_KEY is not set, so only the login can be used.
        </p>
      )}
      {save.isError && <p className="text-tone-danger-fg text-sm">{save.error.message}</p>}
    </div>
  );
}
