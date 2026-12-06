import type { UseMutationResult } from "@tanstack/react-query";
import {
  CircleCheck,
  CircleX,
  ExternalLink,
  GitBranch,
  GitPullRequest,
  Upload,
  type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";

import type { ArtifactReview } from "@/api/types";
import { Notice } from "@/components/Notice";
import { Button } from "@/components/ui/button";
import type { Tone } from "@/lib/status";

type Action = UseMutationResult<unknown, Error, void>;
type Kind = "failed" | "merged" | "unpushed" | "in-review" | "closed" | "ready";

function kindOf(review: ArtifactReview): Kind {
  if (review.error) return "failed";
  if (review.state === "merged") return "merged";
  if (!review.pushed) return "unpushed";
  if (review.state === "closed") return "closed";
  return review.mr_url ? "in-review" : "ready";
}

const LOOK: Record<Kind, { tone: Tone; icon: LucideIcon }> = {
  failed: { tone: "danger", icon: Upload },
  merged: { tone: "success", icon: CircleCheck },
  unpushed: { tone: "neutral", icon: GitBranch },
  "in-review": { tone: "info", icon: GitPullRequest },
  closed: { tone: "warning", icon: CircleX },
  ready: { tone: "warning", icon: GitPullRequest },
};

function MrLink({ review }: { review: ArtifactReview }) {
  if (!review.mr_url) return null;
  return (
    <a
      className="inline-flex items-center gap-1 underline"
      href={review.mr_url}
      target="_blank"
      rel="noreferrer"
    >
      MR #{review.mr_number}
      <ExternalLink aria-hidden className="size-3" />
    </a>
  );
}

function Message(props: { kind: Kind; review: ArtifactReview; base: string }) {
  const { review, base } = props;
  const branch = <span className="font-mono">{review.branch}</span>;
  const messages: Record<Kind, ReactNode> = {
    failed: (
      <>
        Push to {branch} failed: {review.error}
      </>
    ),
    merged: (
      <>
        Merged into {base} <MrLink review={review} />
      </>
    ),
    unpushed: <>Nothing pushed to {branch} yet.</>,
    "in-review": (
      <>
        In review on {branch}: <MrLink review={review} />
      </>
    ),
    closed: <>The MR of {branch} was closed without merging.</>,
    ready: (
      <>
        On branch {branch}, not on {base} yet: create its MR to review and merge it.
      </>
    ),
  };
  return <p>{messages[props.kind]}</p>;
}

function ActionButton(props: { action: Action; icon: LucideIcon; label: string }) {
  const Icon = props.icon;
  return (
    <Button
      size="sm"
      variant="outline"
      disabled={props.action.isPending}
      onClick={() => props.action.mutate()}
    >
      <Icon aria-hidden />
      {props.label}
    </Button>
  );
}

/** Where generated files wait for review: their branch, its push, and its MR into the default branch.
 * `waiting` says what holds until the MR is merged. */
export function ReviewBar(props: {
  review: ArtifactReview | null;
  base: string;
  push: Action;
  createMr: Action;
  waiting?: string;
}) {
  if (props.review === null) return null;
  const kind = kindOf(props.review);
  const error = props.push.error ?? props.createMr.error;
  const action =
    kind === "failed" ? (
      <ActionButton action={props.push} icon={Upload} label="Push again" />
    ) : kind === "ready" || kind === "closed" ? (
      <ActionButton action={props.createMr} icon={GitPullRequest} label="Create MR" />
    ) : undefined;
  const pending = props.waiting && kind !== "merged";
  return (
    <Notice tone={LOOK[kind].tone} icon={LOOK[kind].icon} action={action}>
      <Message kind={kind} review={props.review} base={props.base} />
      {pending && <p>{props.waiting}</p>}
      {error && <p className="text-tone-danger-fg">{error.message}</p>}
    </Notice>
  );
}
