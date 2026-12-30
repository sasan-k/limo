import {
  ClipboardCheck,
  ListTodo,
  Archive,
  Ban,
  BookOpen,
  Circle,
  CircleArrowRight,
  CircleCheck,
  CircleDashed,
  CircleHelp,
  CircleMinus,
  CirclePause,
  CircleX,
  Clock,
  Coffee,
  GitPullRequest,
  Hammer,
  Hand,
  ListChecks,
  LoaderCircle,
  Map as MapIcon,
  MessageCircleQuestion,
  MonitorPlay,
  OctagonAlert,
  ShieldCheck,
  TriangleAlert,
  Wallet,
  type LucideIcon,
} from "lucide-react";

import type { AgentCard, InboxItem, RecentRun, Requirement, Run, ToolCall } from "@/api/types";

/** The six status tones (ui.md › Status badges): what the person should feel about a status. */
export type Tone = "neutral" | "info" | "progress" | "warning" | "success" | "danger";

/** Soft badge colors per tone (tone bg + fg + border tokens from theme.css). */
export const TONE_BADGE: Record<Tone, string> = {
  neutral: "bg-tone-neutral-bg text-tone-neutral-fg border-tone-neutral-border",
  info: "bg-tone-info-bg text-tone-info-fg border-tone-info-border",
  progress: "bg-tone-progress-bg text-tone-progress-fg border-tone-progress-border",
  warning: "bg-tone-warning-bg text-tone-warning-fg border-tone-warning-border",
  success: "bg-tone-success-bg text-tone-success-fg border-tone-success-border",
  danger: "bg-tone-danger-bg text-tone-danger-fg border-tone-danger-border",
};

/** Card surface per tone: a state-tinted card; neutral stays a plain white card. */
export const TONE_SURFACE: Record<Tone, string> = {
  neutral: "bg-card",
  info: "bg-tone-info-bg",
  progress: "bg-tone-progress-bg",
  warning: "bg-tone-warning-bg",
  success: "bg-tone-success-bg",
  danger: "bg-tone-danger-bg",
};

/** Solid tone color for dots and counts. */
export const TONE_SOLID: Record<Tone, string> = {
  neutral: "bg-tone-neutral-solid",
  info: "bg-tone-info-solid",
  progress: "bg-tone-progress-solid",
  warning: "bg-tone-warning-solid",
  success: "bg-tone-success-solid",
  danger: "bg-tone-danger-solid",
};

/** Tone text color, for a status icon shown without its pill. */
export const TONE_TEXT: Record<Tone, string> = {
  neutral: "text-tone-neutral-fg",
  info: "text-tone-info-fg",
  progress: "text-tone-progress-fg",
  warning: "text-tone-warning-fg",
  success: "text-tone-success-fg",
  danger: "text-tone-danger-fg",
};

export type Look = { tone: Tone; icon: LucideIcon; spin?: boolean };

const look = (tone: Tone, icon: LucideIcon, spin = false): Look => ({ tone, icon, spin });
const RUNNING = look("progress", LoaderCircle, true);
const DONE = look("success", CircleCheck);
const FAILED = look("danger", CircleX);

/** Every status the UI shows → tone + icon. The only place status colors are chosen (ADR-15). */
export const STATUS = {
  requirement: {
    new: look("neutral", CircleDashed),
    specifying: RUNNING,
    questions: look("warning", MessageCircleQuestion),
    ticketed: look("info", ListChecks),
    done: DONE,
    failed: FAILED,
  } satisfies Record<Requirement["status"], Look>,
  ticket: {
    todo: look("neutral", Circle),
    planned: look("progress", MapIcon),
    built: look("progress", Hammer),
    verified: look("progress", ShieldCheck),
    qa: look("progress", MonitorPlay),
    docs: look("progress", BookOpen),
    review: look("info", GitPullRequest),
    done: DONE,
    blocked: look("danger", OctagonAlert),
    abandoned: look("neutral", Archive),
    awaiting_approval: look("warning", ClipboardCheck),
  } as Record<string, Look>,
  run: {
    queued: look("neutral", Clock),
    running: RUNNING,
    succeeded: DONE,
    failed: FAILED,
    interrupted: look("warning", CirclePause),
  } satisfies Record<Run["status"], Look>,
  incident: {
    open: look("warning", TriangleAlert),
    resolved: DONE,
    needs_human: look("danger", Hand),
  },
  agent: {
    idle: look("neutral", Coffee),
    active: look("info", LoaderCircle, true),
    stuck: look("danger", OctagonAlert),
  } satisfies Record<AgentCard["state"], Look>,
  inbox: {
    question: look("warning", MessageCircleQuestion),
    escalation: look("danger", Hand),
    budget: look("warning", Wallet),
    approval: look("info", ClipboardCheck),
    todo: look("warning", ListTodo),
  } satisfies Record<InboxItem["kind"], Look>,
  adr: {
    proposed: look("info", CircleDashed),
    accepted: DONE,
    rejected: FAILED,
    superseded: look("neutral", Archive),
  } as Record<string, Look>,
  outcome: {
    moved: look("success", CircleArrowRight),
    blocked: look("danger", OctagonAlert),
    no_change: look("warning", CircleMinus),
    failed: FAILED,
    running: RUNNING,
    done: look("neutral", CircleCheck),
    escalated: look("danger", Hand),
  } satisfies Record<RecentRun["outcome"], Look>,
  call: {
    ok: DONE,
    error: FAILED,
    rejected: look("warning", Ban),
  } satisfies Record<ToolCall["status"], Look>,
};

export type StatusKind = keyof typeof STATUS;

const UNKNOWN = look("neutral", CircleHelp);

/** Tone and icon of one status; an unknown status is neutral with a question mark. */
export function statusLook(kind: StatusKind, status: string): Look {
  return (STATUS[kind] as Record<string, Look>)[status] ?? UNKNOWN;
}
