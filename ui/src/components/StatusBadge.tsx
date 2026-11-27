import type { Requirement } from "@/api/types";
import { Badge } from "@/components/ui/badge";

const VARIANT = {
  new: "outline",
  specifying: "default",
  questions: "destructive",
  ticketed: "secondary",
  done: "secondary",
  failed: "destructive",
} as const;

/** A requirement document's status. */
export function StatusBadge({ status }: { status: Requirement["status"] }) {
  return (
    <Badge variant={VARIANT[status]} data-field="status">
      {status}
    </Badge>
  );
}
