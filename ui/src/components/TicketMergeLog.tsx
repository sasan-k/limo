import type { MrLogEntry } from "@/api/types";
import { formatTime } from "@/lib/format";

function when(e: MrLogEntry): string {
  if (e.tries <= 1) return formatTime(e.at);
  return `${formatTime(e.at)} – ${formatTime(e.last_at)} · ${e.tries} checks`;
}

/** In the ticket details: what each MR check did about merging (auto-merge on, refused and why, waiting,
 * skipped), newest first; the same line on several checks in a row shows once, with its count. A `check`
 * line is what a check decided (sent on, held, or nothing to do and what the MR waits for). */
export function TicketMergeLog({ log }: { log: MrLogEntry[] }) {
  return (
    <ol className="flex flex-col gap-2">
      {log.map((e, i) => (
        <li key={`${e.at}-${i}`} data-field="merge-log" className="flex flex-col gap-0.5 text-sm">
          <span className="text-muted-foreground flex items-center gap-1.5 text-xs">
            {e.kind === "check" && (
              <span data-field="check" className="bg-muted text-foreground rounded px-1.5 py-px font-medium">
                check
              </span>
            )}
            #{e.number} · {when(e)}
          </span>
          <span className="break-words">{e.text}</span>
        </li>
      ))}
    </ol>
  );
}
