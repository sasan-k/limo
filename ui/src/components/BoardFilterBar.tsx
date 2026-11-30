import { Button } from "@/components/ui/button";
import { Select } from "@/components/Select";
import { type BoardFilter, TEXT_MAX_LENGTH } from "@/lib/boardFilter";

const ALL = "All";

/** Requirement and text filters of the Board with Clear (REQ-84, REQ-85, REQ-95). */
export function BoardFilterBar(props: {
  requirements: string[];
  filter: BoardFilter;
  onChange: (filter: BoardFilter) => void;
  onClear: () => void;
}) {
  const { filter, onChange } = props;
  return (
    <div role="group" aria-label="Board filter" className="flex flex-wrap items-center gap-3">
      <Select
        label="Requirement"
        value={filter.requirement ?? ALL}
        options={[ALL, ...props.requirements]}
        onChange={(v) => onChange({ ...filter, requirement: v === ALL ? null : v })}
      />
      <label className="flex items-center gap-2 text-sm">
        Search
        <input
          type="search"
          className="rounded-md border border-border bg-background px-2 py-1"
          maxLength={TEXT_MAX_LENGTH}
          value={filter.text}
          onChange={(e) => onChange({ ...filter, text: e.target.value })}
        />
      </label>
      <Button variant="outline" size="sm" onClick={props.onClear}>
        Clear
      </Button>
    </div>
  );
}
