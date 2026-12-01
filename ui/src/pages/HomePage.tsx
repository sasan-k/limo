import { useQuery } from "@tanstack/react-query";
import { Bot, CircleCheck, Coins, FileText, GitBranch, Inbox, SquareKanban, Ticket } from "lucide-react";

import { getJson } from "@/api/client";
import { useRepos } from "@/api/projects";
import type { AgentCard, Board, CostTotals, InboxItem } from "@/api/types";
import { AgentActivity } from "@/components/home/AgentActivity";
import { AgentCostBars } from "@/components/home/AgentCostBars";
import { NeedsYou } from "@/components/home/NeedsYou";
import { Panel, PanelState } from "@/components/home/Panel";
import { RequirementList } from "@/components/home/RequirementList";
import { StatTiles, type Stat } from "@/components/home/StatTiles";
import { TicketStages } from "@/components/home/TicketStages";
import { ProjectGate } from "@/components/ProjectGate";
import { liveTickets, percent, requirementProgress } from "@/lib/dashboard";
import { formatUsd } from "@/lib/format";
import { PAGE_HUE } from "@/lib/hues";

export type Go = (page: string) => void;

/** The four live queries Home reads; same keys as the other pages, so SSE events refresh them too. */
function useHomeData(project: string) {
  const path = `/api/projects/${encodeURIComponent(project)}`;
  const board = useQuery({ queryKey: ["board", project], queryFn: () => getJson<Board>(`${path}/board`) });
  const costs = useQuery({
    queryKey: ["costs", project],
    queryFn: () => getJson<CostTotals>(`${path}/costs`),
  });
  const cards = useQuery({
    queryKey: ["agent-cards"],
    queryFn: () => getJson<AgentCard[]>("/api/agent-cards"),
  });
  const inbox = useQuery({ queryKey: ["inbox"], queryFn: () => getJson<InboxItem[]>("/api/inbox") });
  const waiting = Array.isArray(inbox.data) ? inbox.data.filter((i) => i.project === project) : undefined;
  return { board, costs, cards, inbox, waiting };
}

type HomeData = ReturnType<typeof useHomeData>;

function ticketStats(board: Board | undefined): Stat[] {
  const live = board ? liveTickets(board.tickets) : undefined;
  const done = live?.filter((t) => t.status === "done").length ?? 0;
  return [
    { label: "Tickets", value: live ? String(live.length) : "—", note: "on the board", icon: Ticket, hue: 4 },
    {
      label: "Done",
      value: live ? `${percent(done, live.length)}%` : "—",
      note: live ? `${done} of ${live.length} tickets` : "",
      icon: CircleCheck,
      hue: 3,
      tone: live && live.length > 0 && done === live.length ? "success" : "neutral",
    },
  ];
}

function agentStat(cards: AgentCard[]): Stat {
  const working = cards.filter((c) => c.state === "active").length;
  const stuck = cards.filter((c) => c.state === "stuck").length;
  return {
    label: "Working",
    value: String(working),
    note: stuck ? `${stuck} stuck` : `of ${cards.length} agents`,
    icon: Bot,
    hue: 1,
    tone: stuck ? "danger" : working ? "progress" : "neutral",
  };
}

function headline(data: HomeData): Stat[] {
  const rqs = data.costs.data?.per_requirement;
  return [
    ...ticketStats(data.board.data),
    {
      label: "Requirements",
      value: rqs ? String(rqs.length) : "—",
      note: rqs ? `${rqs.filter((r) => r.status === "done").length} done` : "",
      icon: FileText,
      hue: 2,
    },
    agentStat(data.cards.data ?? []),
    {
      label: "Needs you",
      value: data.waiting ? String(data.waiting.length) : "—",
      note: "in the inbox",
      icon: Inbox,
      hue: 7,
      tone: data.waiting?.length ? "warning" : "neutral",
    },
    {
      label: "Spent",
      value: data.costs.data ? formatUsd(data.costs.data.overall) : "—",
      note: "on this project",
      icon: Coins,
      hue: 8,
    },
  ];
}

/** Project name with each of its repos (git URL and default branch), on the brand gradient. */
function Banner({ project }: { project: string }) {
  const repos = useRepos(project).data ?? [];
  return (
    <div className="flex flex-col gap-2 rounded-lg bg-(image:--brand-gradient) px-6 py-5 text-white shadow-sm">
      <span className="text-xs font-medium tracking-wide uppercase">Project</span>
      <h1 data-testid="home-project" className="text-3xl font-semibold tracking-tight">
        {project}
      </h1>
      <ul aria-label="repos" className="flex flex-col gap-1.5">
        {repos.map((r) => (
          <li key={r.name} className="flex min-w-0 flex-wrap items-center gap-2 font-mono text-xs">
            {repos.length > 1 && <span className="font-sans font-semibold">{r.name}</span>}
            <span className="min-w-0 truncate">{r.git_url}</span>
            <span className="flex items-center gap-1.5 rounded-md bg-white/15 px-2 py-0.5">
              <GitBranch aria-hidden className="size-3.5" />
              {r.default_branch}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

type Props = { project: string; data: HomeData; go: Go };
const link = (go: Go, page: string) => ({ label: page, onClick: () => go(page) });

function Requirements({ data, go }: Props) {
  const { board, costs } = data;
  return (
    <Panel
      title="Requirements"
      icon={FileText}
      hue={PAGE_HUE.Plan!}

      more={link(go, "Plan")}
    >
      {costs.data && board.data ? (
        <RequirementList rows={requirementProgress(costs.data.per_requirement, board.data.tickets)} />
      ) : (
        <PanelState pending={costs.isPending || board.isPending} error={costs.error ?? board.error} />
      )}
    </Panel>
  );
}

function ActivityPanel({ project, data, go }: Props) {
  const { cards } = data;
  return (
    <Panel title="Agent activity" icon={Bot} hue={PAGE_HUE.Agents!} more={link(go, "Agents")}>
      {cards.data ? (
        <AgentActivity cards={cards.data} project={project} />
      ) : (
        <PanelState pending={cards.isPending} error={cards.error} />
      )}
    </Panel>
  );
}

function CostPanel({ data, go }: Props) {
  const { costs } = data;
  return (
    <Panel title="Cost by agent" icon={Coins} hue={PAGE_HUE.Cost!} more={link(go, "Cost")}>
      {costs.data ? (
        <AgentCostBars perAgent={costs.data.per_agent} />
      ) : (
        <PanelState pending={costs.isPending} error={costs.error} />
      )}
    </Panel>
  );
}

/** Two columns on wide screens: project work on the left, people and agents on the right. */
function Sections(props: Props) {
  const { board, inbox, waiting } = props.data;
  return (
    <div className="grid items-start gap-6 lg:grid-cols-3">
      <div className="flex min-w-0 flex-col gap-6 lg:col-span-2">
        <Panel title="Tickets" icon={SquareKanban} hue={PAGE_HUE.Board!} more={link(props.go, "Board")}>
          {board.data ? (
            <TicketStages tickets={board.data.tickets} />
          ) : (
            <PanelState pending={board.isPending} error={board.error} />
          )}
        </Panel>
        <Requirements {...props} />
        <CostPanel {...props} />
      </div>
      <div className="flex min-w-0 flex-col gap-6">
        <Panel title="Needs you" icon={Inbox} hue={PAGE_HUE.Inbox!} more={link(props.go, "Inbox")}>
          {waiting ? (
            <NeedsYou items={waiting} />
          ) : (
            <PanelState pending={inbox.isPending} error={inbox.error} />
          )}
        </Panel>
        <ActivityPanel {...props} />
      </div>
    </div>
  );
}

function HomeBody({ project, go }: { project: string; go: Go }) {
  const data = useHomeData(project);
  return (
    <div className="flex flex-col gap-6">
      <Banner project={project} />
      <StatTiles stats={headline(data)} />
      <Sections project={project} data={data} go={go} />
    </div>
  );
}

/** The chosen project at a glance: headline numbers, tickets by stage, requirements with
 * progress and cost, what waits for a human, agent activity and cost per agent; all live. */
export function HomePage({ go }: { go: Go }) {
  return <ProjectGate>{(project) => <HomeBody project={project} go={go} />}</ProjectGate>;
}
