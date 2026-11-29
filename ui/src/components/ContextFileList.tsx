import type { ContextFile } from "@/api/types";
import { StatusBadge } from "@/components/StatusBadge";

const GROUPS: { group: ContextFile["group"]; title: string }[] = [
  { group: "snapshot", title: "Snapshot" },
  { group: "rules", title: "Rules" },
  { group: "decisions", title: "Decisions" },
  { group: "questions", title: "Questions" },
];

function FileRow(props: { file: ContextFile; selected: boolean; onSelect: () => void }) {
  const { file } = props;
  return (
    <li>
      <button
        type="button"
        aria-current={props.selected ? "true" : undefined}
        className="hover:bg-muted aria-[current=true]:bg-accent-soft focus-visible:ring-ring flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-inset"
        onClick={props.onSelect}
      >
        <span className="truncate font-mono text-xs">{file.path.replace(/^context\//, "")}</span>
        {file.status && <StatusBadge kind="adr" status={file.status} />}
      </button>
    </li>
  );
}

/** The context/ files on the default branch, grouped: snapshot, rules, decisions (ADRs), questions. */
export function ContextFileList(props: {
  files: ContextFile[];
  selected: string | null;
  onSelect: (path: string) => void;
}) {
  return (
    <nav aria-label="context files" className="flex flex-col gap-1 py-2">
      {GROUPS.map(({ group, title }) => {
        const files = props.files.filter((f) => f.group === group);
        if (files.length === 0) return null;
        return (
          <section key={group} aria-label={title} className="flex flex-col">
            <h3 className="text-muted-foreground px-3 pt-2 pb-1 text-xs font-medium tracking-wide uppercase">
              {title}
            </h3>
            <ul className="flex flex-col">
              {files.map((f) => (
                <FileRow
                  key={f.path}
                  file={f}
                  selected={f.path === props.selected}
                  onSelect={() => props.onSelect(f.path)}
                />
              ))}
            </ul>
          </section>
        );
      })}
    </nav>
  );
}
