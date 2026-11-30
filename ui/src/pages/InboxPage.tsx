import { useQuery } from "@tanstack/react-query";

import { getJson } from "@/api/client";
import type { InboxItem } from "@/api/types";
import { InboxEntry } from "@/components/InboxEntry";
import { EmptyState, ErrorNote, Loading } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { PAGE_ICON } from "@/lib/icons";

function Items() {
  const items = useQuery({ queryKey: ["inbox"], queryFn: () => getJson<InboxItem[]>("/api/inbox") });
  if (items.isPending) return <Loading label="Loading inbox" />;
  if (items.isError)
    return <ErrorNote message="Could not load the inbox." onRetry={() => void items.refetch()} />;
  if (items.data.length === 0)
    return <EmptyState icon={PAGE_ICON.Inbox}>Nothing waiting for you.</EmptyState>;
  return (
    <section aria-label="inbox" className="flex max-w-3xl flex-col gap-4">
      {items.data.map((item) => (
        <InboxEntry key={item.id} item={item} />
      ))}
    </section>
  );
}

/** Waiting for a human: escalations, budget holds, spec questions and approvals (REQ-41, REQ-77). */
export function InboxPage() {
  return (
    <>
      <PageHeader
        icon={PAGE_ICON.Inbox}
        title="Inbox"
        description="Spec questions, escalations, budget holds and stages awaiting approval."
      />
      <Items />
    </>
  );
}
