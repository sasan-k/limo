import {
  Archive,
  Blocks,
  BookOpen,
  Bot,
  Coins,
  Gauge,
  ScanSearch,
  ListFilter,
  Stethoscope,
  FileSearch,
  FileText,
  Hammer,
  Inbox,
  LayoutDashboard,
  ClipboardCheck,
  LifeBuoy,
  Map as MapIcon,
  MonitorPlay,
  ScrollText,
  Settings,
  ShieldCheck,
  SquareKanban,
  type LucideIcon,
} from "lucide-react";
import { createElement } from "react";

/** One icon per page (ui.md › Icons). */
export const PAGE_ICON = {
  Board: SquareKanban,
  Home: LayoutDashboard,
  Agents: Bot,
  Plan: FileText,
  Architecture: Blocks,
  Inbox: Inbox,
  Prompts: ScrollText,
  Cost: Coins,
  Tokens: Gauge,
  Resolver: LifeBuoy,
  Settings: Settings,
} satisfies Record<string, LucideIcon>;

const AGENT_ICON: Record<string, LucideIcon> = {
  architecture: Blocks,
  spec: FileSearch,
  plan: MapIcon,
  build: Hammer,
  verify: ShieldCheck,
  close: Archive,
  resolver: LifeBuoy,
  guide: ClipboardCheck,
  auditor: ScanSearch,
  troubleshooter: Stethoscope,
  triage: ListFilter,
  qa: MonitorPlay,
  docs: BookOpen,
};

/** One icon per agent, used on its card, in run lists and wherever its name appears. */
export function agentIcon(agent: string): LucideIcon {
  return AGENT_ICON[agent] ?? Bot;
}

/** An agent's icon as an element (decorative). */
export function AgentIcon({ agent, className }: { agent: string; className?: string }) {
  return createElement(agentIcon(agent), { "aria-hidden": true, className });
}
