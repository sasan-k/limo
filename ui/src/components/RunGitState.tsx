import type { Run } from "@/api/types";
import { TONE_TEXT } from "@/lib/status";
import { cn } from "@/lib/utils";

function Count({ n, label, warn }: { n: number | null; label: string; warn: boolean }) {
  return (
    <span className={cn("bg-muted rounded-md px-2 py-0.5", warn && TONE_TEXT.warning)}>
      <b className="font-mono tabular-nums">{n ?? "–"}</b> {label}
    </span>
  );
}

/** A build run's worktree when it ended: files it left uncommitted, commits it made, and the branch's
 * commits not on origin yet. Uncommitted or unpushed work shows in amber: it is not on the MR. */
export function RunGitState({ run }: { run: Run }) {
  const git = run.git;
  if (!git) return null;
  return (
    <section aria-label="git" className="flex flex-col gap-1">
      <h4 className="text-xs font-semibold">Git when it ended</h4>
      <p className="flex flex-wrap gap-2 text-xs">
        <Count
          n={git.uncommitted}
          label={`uncommitted ${git.uncommitted === 1 ? "file" : "files"}`}
          warn={git.uncommitted > 0}
        />
        <Count n={git.commits} label={git.commits === 1 ? "commit made" : "commits made"} warn={false} />
        <Count n={git.unpushed} label="not pushed" warn={(git.unpushed ?? 0) > 0} />
      </p>
      {git.files.length > 0 && (
        <ul aria-label="uncommitted files" className="text-muted-foreground font-mono text-xs">
          {git.files.map((f) => (
            <li key={f}>{f}</li>
          ))}
          {git.uncommitted > git.files.length && <li>…and {git.uncommitted - git.files.length} more</li>}
        </ul>
      )}
    </section>
  );
}
