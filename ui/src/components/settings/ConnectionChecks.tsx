import { CircleCheck, CircleX } from "lucide-react";

import type { ConnectionCheck } from "@/api/types";
import { cn } from "@/lib/utils";

const CHECK_LABEL: Record<ConnectionCheck["name"], string> = {
  git: "Git remote",
  host: "Host API",
  push: "Push access",
};

function CheckRow({ check }: { check: ConnectionCheck }) {
  const Icon = check.ok ? CircleCheck : CircleX;
  return (
    <li className="flex items-start gap-2 text-sm">
      <Icon
        aria-hidden
        className={cn("mt-0.5 size-4 shrink-0", check.ok ? "text-tone-success-fg" : "text-tone-danger-fg")}
      />
      <span className="font-medium">{CHECK_LABEL[check.name]}</span>
      <span className="text-muted-foreground min-w-0 break-words">
        <span className="sr-only">{check.ok ? "ok: " : "failed: "}</span>
        {check.detail}
      </span>
    </li>
  );
}

/** The result of a connection test: one row per check (git remote, host API, push access). */
export function ConnectionChecks({ checks }: { checks: ConnectionCheck[] }) {
  return (
    <ul aria-label="connection checks" className="flex flex-col gap-1.5">
      {checks.map((c) => (
        <CheckRow key={c.name} check={c} />
      ))}
    </ul>
  );
}

/** `/api/projects/<project>/repos/<repo>/<rest>`. */
export function repoPath(project: string, repo: string, rest = ""): string {
  const base = `/api/projects/${encodeURIComponent(project)}/repos/${encodeURIComponent(repo)}`;
  return rest ? `${base}/${rest}` : base;
}
