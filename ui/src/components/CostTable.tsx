import { formatUsd } from "@/lib/format";

/** One cost total as a two-column table: label → dollars. */
export function CostTable({ title, rows }: { title: string; rows: Array<[string, string]> }) {
  return (
    <section
      aria-label={title}
      className="bg-card flex flex-col overflow-hidden rounded-lg shadow-xs"
    >
      <h2 className="border-b border-border px-4 py-2.5 text-sm font-semibold">{title}</h2>
      {rows.length === 0 ? (
        <p className="text-muted-foreground px-4 py-3 text-sm">No cost yet.</p>
      ) : (
        <table className="text-sm">
          <tbody>
            {rows.map(([label, amount]) => (
              <tr key={label} className="border-b border-border last:border-b-0">
                <th scope="row" className="px-4 py-2 text-left font-normal">
                  {label}
                </th>
                <td className="px-4 py-2 text-right font-mono tabular-nums">{formatUsd(amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
