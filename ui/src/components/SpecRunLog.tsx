import type { SpecRun, ToolCall } from "@/api/types";
import { ErrorNote } from "@/components/Notice";
import { RichText } from "@/components/RichText";
import { RunMeta } from "@/components/RunMeta";
import { StatusBadge } from "@/components/StatusBadge";

const TH = "text-muted-foreground py-1.5 pr-3 text-xs font-medium tracking-wide uppercase";

function CallRows({ calls }: { calls: ToolCall[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr>
            <th className={TH}>tool</th>
            <th className={TH}>target</th>
            <th className={TH}>status</th>
            <th className={TH}>result</th>
          </tr>
        </thead>
        <tbody>
          {calls.map((call, i) => (
            <tr key={`${call.seq}-${i}`} className="border-t border-border align-top">
              <td className="py-1.5 pr-3">{call.name}</td>
              <td className="py-1.5 pr-3 font-mono text-xs break-all">{call.target}</td>
              <td className="py-1.5 pr-3">
                <StatusBadge kind="call" status={call.status} />
              </td>
              <td className="text-muted-foreground py-1.5 text-xs break-all">{call.summary}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Preloads({ preloads }: { preloads: ToolCall[] }) {
  return (
    <div className="flex flex-col gap-1">
      <h4 className="text-sm font-medium">Loaded into the prompt</h4>
      <ul
        aria-label="preloaded files"
        className="bg-muted flex flex-col gap-0.5 rounded-md px-3 py-2 text-sm"
      >
        {preloads.map((p) => (
          <li key={p.target}>
            <span className="font-mono text-xs">{p.target}</span>{" "}
            <span className="text-muted-foreground text-xs">({p.summary})</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Report({ text }: { text: string }) {
  return (
    <div className="flex flex-col gap-1">
      <h4 className="text-sm font-medium">Report</h4>
      <RichText text={text} className="bg-muted max-h-64 overflow-auto rounded-md px-3 py-2 text-xs" />
    </div>
  );
}

/** One agent run (spec or architecture): what was put into its prompt, what it read or ran on demand,
 * its tokens and cost and, when asked for, the report it ended with. */
export function SpecRunLog(props: { spec: SpecRun; label?: string; report?: boolean }) {
  const { run, calls: all } = props.spec;
  const preloads = all.filter((c) => c.name === "preload");
  const calls = all.filter((c) => c.name !== "preload");
  return (
    <section
      aria-label={`${props.label ?? "spec run"} ${run.id}`}
      className="flex flex-col gap-3 rounded-md border border-border p-4"
    >
      <RunMeta run={run} />
      {run.error && <ErrorNote message={run.error} />}
      {preloads.length > 0 && <Preloads preloads={preloads} />}
      <div className="flex flex-col gap-1">
        <h4 className="text-sm font-medium">Read and run on demand</h4>
        {calls.length === 0 ? (
          <p className="text-muted-foreground text-sm">Nothing yet.</p>
        ) : (
          <CallRows calls={calls} />
        )}
      </div>
      {props.report && run.output && <Report text={run.output} />}
    </section>
  );
}
