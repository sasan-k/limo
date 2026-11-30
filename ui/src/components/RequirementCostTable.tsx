import type { RequirementCost } from "@/api/types";
import { StatusBadge } from "@/components/StatusBadge";
import { formatUsd } from "@/lib/format";
import { HUE_SOFT, requirementHue } from "@/lib/hues";
import { cn } from "@/lib/utils";

const TH = "text-muted-foreground px-4 py-2 text-xs font-medium tracking-wide uppercase";

function Row(props: { row: RequirementCost; selected: boolean; onSelect: () => void }) {
  const r = props.row;
  return (
    <tr
      aria-selected={props.selected}
      className="hover:bg-muted aria-selected:bg-accent-soft cursor-pointer border-b border-border last:border-b-0"
      onClick={props.onSelect}
    >
      <th scope="row" className="px-4 py-2 font-normal">
        <button
          type="button"
          className="focus-visible:ring-ring flex items-center gap-2 rounded-sm text-left outline-none focus-visible:ring-2"
        >
          <span
            className={cn(
              "rounded-md px-1.5 font-mono text-xs leading-5",
              HUE_SOFT[requirementHue(r.requirement)],
            )}
          >
            {r.requirement}
          </span>
          <span className="line-clamp-1">{r.title || "Untitled"}</span>
        </button>
      </th>
      <td className="px-4 py-2">
        <StatusBadge kind="requirement" status={r.status} />
      </td>
      <td className="px-4 py-2 text-right font-mono tabular-nums" title={r.tickets.join(", ")}>
        {r.tickets.length}
      </td>
      <td className="px-4 py-2 text-right font-mono font-semibold tabular-nums">{formatUsd(r.cost)}</td>
    </tr>
  );
}

/** Cost per requirement document (its spec runs + every run on its tickets) with its status;
 * clicking a row filters the page to it, clicking it again clears the filter. */
export function RequirementCostTable(props: {
  rows: RequirementCost[];
  selected: string;
  onSelect: (requirement: string) => void;
}) {
  return (
    <section aria-label="By requirement" className="bg-card overflow-hidden rounded-lg shadow-xs">
      <h2 className="border-b border-border px-4 py-2.5 text-sm font-semibold">By requirement</h2>
      {props.rows.length === 0 ? (
        <p className="text-muted-foreground px-4 py-3 text-sm">No requirement documents yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-border">
                <th className={TH}>requirement</th>
                <th className={TH}>status</th>
                <th className={cn(TH, "text-right")}>tickets</th>
                <th className={cn(TH, "text-right")}>cost</th>
              </tr>
            </thead>
            <tbody>
              {props.rows.map((r) => (
                <Row
                  key={r.requirement}
                  row={r}
                  selected={r.requirement === props.selected}
                  onSelect={() => props.onSelect(r.requirement)}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
