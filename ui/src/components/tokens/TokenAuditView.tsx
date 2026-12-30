import { CircleHelp } from "lucide-react";

import type { TokenAudit } from "@/api/types";
import { Notice } from "@/components/Notice";
import { AuditAnalysis } from "@/components/tokens/AuditAnalysis";
import { CacheRefreshes, Waste } from "@/components/tokens/AuditFindings";
import { AuditRuns } from "@/components/tokens/AuditRuns";
import { AuditTiles } from "@/components/tokens/AuditTiles";
import { CostlyRuns } from "@/components/tokens/CostlyRuns";

function Unknowns({ notes }: { notes: string[] }) {
  return (
    <Notice tone="info" icon={CircleHelp}>
      <div className="flex flex-col gap-1">
        <span className="font-medium">What this audit cannot tell</span>
        <ul className="list-disc pl-4 text-xs">
          {notes.map((u) => (
            <li key={u}>{u}</li>
          ))}
        </ul>
      </div>
    </Notice>
  );
}

/** A ticket's or requirement's token audit: totals, the high-cost runs and why, each run with its turns, cache refreshes with their
 * cause, what may have been sent for nothing, what the data cannot tell, and the auditor's analysis. */
export function TokenAuditView({ project, audit }: { project: string; audit: TokenAudit }) {
  return (
    <div className="flex flex-col gap-6">
      <AuditTiles audit={audit} />
      <CostlyRuns audit={audit} />
      <AuditAnalysis project={project} scope={audit.scope} />
      <AuditRuns audit={audit} />
      <CacheRefreshes audit={audit} />
      <Waste audit={audit} />
      <Unknowns notes={audit.unknowns} />
    </div>
  );
}
