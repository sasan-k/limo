import { Activity, LifeBuoy, Wrench } from "lucide-react";
import { useState } from "react";

import type { TicketDetail } from "@/api/types";
import { CheckMrButton } from "@/components/CheckMrButton";
import { QueueButton } from "@/components/QueueButton";
import { activityRun, RunActivityPanel } from "@/components/RunActivity";
import { StartBuildButton } from "@/components/StartBuildButton";
import { TicketAskResolver } from "@/components/TicketAskResolver";
import { TicketFeedback } from "@/components/TicketFeedback";
import { SummarizeButton, SummaryCard, useTicketSummary } from "@/components/TicketSummary";
import { Button } from "@/components/ui/button";
import { HUE_SOFT, type Hue } from "@/lib/hues";
import { cn } from "@/lib/utils";

type Panel = "build" | "resolver" | "activity";

function Toggle(props: {
  hue: Hue;
  icon: typeof Activity;
  label: string;
  open: boolean;
  onClick: () => void;
}) {
  const Icon = props.icon;
  return (
    <Button
      size="sm"
      variant="outline"
      aria-expanded={props.open}
      className={cn(
        "border-transparent hover:brightness-95",
        HUE_SOFT[props.hue],
        props.open && "ring-2 ring-current/40",
      )}
      onClick={props.onClick}
    >
      <Icon aria-hidden />
      {props.label}
    </Button>
  );
}

type BarProps = { project: string; queued: boolean; detail: TicketDetail };

/** Queue a todo ticket, start a planned one's build, check an open MR. */
function StageButtons({ project, queued, detail }: BarProps) {
  const { ticket } = detail;
  const mrOpen = ticket.mr?.state === "open";
  return (
    <>
      {ticket.status === "todo" && <QueueButton project={project} id={ticket.id} queued={queued} />}
      {ticket.status === "planned" && !mrOpen && <StartBuildButton project={project} detail={detail} />}
      {mrOpen && <CheckMrButton project={project} id={ticket.id} />}
    </>
  );
}

function Toggles(props: { detail: TicketDetail; panel: Panel | null; toggle: (p: Panel) => void }) {
  const { ticket } = props.detail;
  const live = ticket.status !== "done" && ticket.status !== "abandoned";
  const activity = activityRun(props.detail.runs);
  const toggle = (p: Panel) => ({ open: props.panel === p, onClick: () => props.toggle(p) });
  return (
    <>
      {live && ticket.mr?.state === "open" && (
        <Toggle hue={4} icon={Wrench} label="Fix on MR" {...toggle("build")} />
      )}
      {live && <Toggle hue={6} icon={LifeBuoy} label="Ask resolver" {...toggle("resolver")} />}
      {activity.run && (
        <Toggle
          hue={5}
          icon={Activity}
          label={activity.live ? "What is it doing?" : "What happened?"}
          {...toggle("activity")}
        />
      )}
    </>
  );
}

function OpenPanel({
  project,
  detail,
  panel,
}: {
  project: string;
  detail: TicketDetail;
  panel: Panel | null;
}) {
  const { ticket } = detail;
  const activity = activityRun(detail.runs);
  if (panel === "build")
    return (
      <div className="bg-hue-4-bg/40 ring-hue-4-border rounded-xl p-3 ring-1">
        <TicketFeedback project={project} id={ticket.id} />
      </div>
    );
  if (panel === "resolver")
    return (
      <div className="bg-hue-6-bg/40 ring-hue-6-border rounded-xl p-3 ring-1">
        <TicketAskResolver project={project} id={ticket.id} status={ticket.status} />
      </div>
    );
  if (panel === "activity" && activity.run)
    return <RunActivityPanel run={activity.run} live={activity.live} />;
  return null;
}

/** Every action on the ticket in one bar: queue or start it, check its MR, tell Build what to fix on the MR,
 * ask the resolver, see what its run is doing or did, summarize it. The two that take words open one text
 * box under the bar; the latest summary shows under it too. */
export function TicketActionBar(props: BarProps) {
  const [panel, setPanel] = useState<Panel | null>(null);
  const summary = useTicketSummary(props.project, props.detail.ticket.id);
  const toggle = (p: Panel) => setPanel((cur) => (cur === p ? null : p));
  return (
    <section aria-label="actions" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-start gap-2">
        <StageButtons {...props} />
        <Toggles detail={props.detail} panel={panel} toggle={toggle} />
        <SummarizeButton summary={summary} />
      </div>
      <OpenPanel project={props.project} detail={props.detail} panel={panel} />
      <SummaryCard summary={summary} />
    </section>
  );
}
