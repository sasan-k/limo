import { screen, within } from "@testing-library/react";

import type { AgentCard, EngineSettings, ModelList, Project, Repo } from "@/api/types";

import { card, renderApp, serveApi } from "./harness";

/** The Settings page's engine stub: one project, shop, with its first repo. */
export const SHOP: Project = {
  id: "p-1",
  name: "shop",
  git_url: "git@github.com:acme/shop.git",
  host: "github",
  status: "ready",
  default_branch: "main",
  workspace: "/data/workspaces/shop",
  created_at: "2026-11-26T14:05:00+00:00",
  approval_mode: "auto",
};

export const ENGINE: EngineSettings = {
  github_token_set: true,
  gitlab_auth: "glab",
  anthropic_key_set: true,
  agent_backend: "claude-cli",
  max_concurrent_tickets: 1,
  max_active_tickets: 2,
  max_turns: 50,
  command_timeout_s: 600,
  run_timeout_s: 1800,
  data_dir: "/data",
};

export const SHOP_REPO: Repo = {
  name: "shop",
  git_url: SHOP.git_url,
  host: "github",
  default_branch: "main",
  workspace: SHOP.workspace,
  created_at: SHOP.created_at,
  primary: true,
};

export const BUILT_IN: ModelList = {
  source: "built-in",
  models: [{ id: "claude-opus-5-5", label: "Opus 5.5" }],
  base_url: null,
  fetched_at: null,
};

export const CARDS: AgentCard[] = [card({ agent: "plan", model: "claude-opus-5-5" }), card()];

export function serve(extra: Record<string, unknown> = {}, projects: Project[] = [SHOP]) {
  const routes = {
    current: {
      "/api/projects": projects,
      "/api/projects/shop/approval-mode": { approval_mode: "auto" },
      "/api/projects/shop/repos": [SHOP_REPO],
      "/api/projects/shop/repos/shop/commit-author": {
        name: "Dev",
        email: "dev@corp.example",
        scope: "user",
      },
      "/api/projects/shop/repos/shop/reviewers": { reviewers: [] },
      "/api/projects/shop/repos/shop/labels": { labels: [] },
      "/api/projects/shop/repos/shop/auto-merge": { auto_merge: false },
      "/api/agent-cards": CARDS,
      "/api/context-audit": { enabled: false },
      "/api/triage": { enabled: true },
      "/api/budgets/defaults": { ticket: "10.000000", agent: "5.000000" },
      "/api/engine-settings": ENGINE,
      "/api/agent-cli": { cli: "claude", auth: "login", api_key_set: true },
      "/api/models": BUILT_IN,
      ...extra,
    } as Record<string, unknown>,
  };
  return { routes, calls: serveApi(routes) };
}

export async function repo() {
  renderApp("Settings");
  return within(await screen.findByRole("article", { name: "repo shop" }));
}
