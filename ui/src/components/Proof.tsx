import { CircleCheck, CircleMinus, CircleX } from "lucide-react";

import { evidenceUrl, useProof } from "@/api/proof";
import type { DocsResult, QaCheck, QaProof } from "@/api/types";
import { Evidence } from "@/components/Evidence";
import { ErrorNote, Loading } from "@/components/Notice";
import { TONE_BADGE, TONE_TEXT, type Tone } from "@/lib/status";
import { cn } from "@/lib/utils";

const VERDICT: Record<QaProof["result"], { tone: Tone; text: string }> = {
  passed: { tone: "success", text: "It works" },
  failed: { tone: "danger", text: "It does not work" },
  blocked: { tone: "warning", text: "QA could not try it" },
};

const CHECK: Record<QaCheck["result"], { tone: Tone; icon: typeof CircleCheck; text: string }> = {
  passed: { tone: "success", icon: CircleCheck, text: "Passed" },
  failed: { tone: "danger", icon: CircleX, text: "Failed" },
  skipped: { tone: "neutral", icon: CircleMinus, text: "Skipped" },
};

type Target = { project: string; ticket: string };

function Check({ project, ticket, round, check }: Target & { round: number; check: QaCheck }) {
  const look = CHECK[check.result];
  const Icon = look.icon;
  return (
    <li className="flex flex-col gap-2">
      <div className="flex items-start gap-2">
        <Icon aria-label={look.text} className={cn("mt-0.5 size-4 shrink-0", TONE_TEXT[look.tone])} />
        <div className="flex flex-col">
          <span className="font-medium">{check.title}</span>
          <span className="text-muted-foreground">{check.note}</span>
        </div>
      </div>
      {(check.evidence ?? []).map((file) => (
        <Evidence
          key={file}
          url={evidenceUrl(project, ticket, round, file)}
          file={file}
          title={check.title}
        />
      ))}
    </li>
  );
}

/** What QA saw using the change: its verdict in a line, then each check with its evidence. */
function Qa({ project, ticket, qa }: Target & { qa: QaProof }) {
  const verdict = VERDICT[qa.result];
  return (
    <section aria-label="QA proof" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className={cn("rounded-full border px-2 py-0.5 text-xs font-medium", TONE_BADGE[verdict.tone])}>
          {verdict.text}
        </span>
        <span>{qa.summary}</span>
      </div>
      <ul className="flex flex-col gap-4">
        {(qa.checks ?? []).map((check, i) => (
          <Check key={i} project={project} ticket={ticket} round={qa.round} check={check} />
        ))}
      </ul>
    </section>
  );
}

function Docs({ docs }: { docs: DocsResult }) {
  return (
    <section aria-label="user guide" className="flex flex-col gap-0.5">
      <h4 className="font-semibold">
        {docs.result === "updated" ? "User guide updated" : "User guide unchanged"}
      </h4>
      {docs.summary && <p>{docs.summary}</p>}
      {!!docs.files?.length && (
        <p className="text-muted-foreground font-mono text-xs break-words">{docs.files.join(" · ")}</p>
      )}
    </section>
  );
}

/** The proof a person decides on: what QA saw, then what changed in the user guide. `round`: that QA round only. */
export function Proof({ project, ticket, round }: Target & { round?: string }) {
  const proof = useProof(project, ticket, round);
  if (proof.isPending) return <Loading label="Loading the proof" />;
  if (proof.isError) return <ErrorNote message={proof.error.message} />;
  const { qa, docs } = proof.data;
  return (
    <div className="flex flex-col gap-4 text-sm">
      {qa && <Qa project={project} ticket={ticket} qa={qa} />}
      {docs && round === undefined && <Docs docs={docs} />}
    </div>
  );
}
