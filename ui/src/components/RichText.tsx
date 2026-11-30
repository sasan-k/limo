import { Fragment } from "react";

import { highlight, type Kind } from "@/lib/richText";
import { cn } from "@/lib/utils";

/** One look per piece kind: titles and keywords stand apart from the descriptive text around them. */
const LOOK: Record<Kind, string> = {
  tag: "font-bold text-hue-1-fg",
  keyword: "font-bold text-hue-4-fg",
  title: "font-semibold text-foreground",
  step: "font-bold text-hue-2-fg",
  quoted: "text-hue-3-fg",
  heading: "font-bold text-hue-4-fg",
  marker: "font-bold text-hue-8-fg",
  id: "font-semibold text-hue-5-fg",
  code: "rounded-sm bg-hue-6-bg px-1 text-hue-6-fg",
  strong: "font-semibold text-foreground",
  key: "font-semibold text-hue-8-fg",
  comment: "text-muted-foreground",
  text: "",
};

/** A plain text block (scenario, plan, report, context doc) with its structure colored; same text, same layout. */
export function RichText({ text, className }: { text: string; className?: string }) {
  return (
    <pre className={cn("whitespace-pre-wrap", className)}>
      {highlight(text).map((line, i) => (
        <Fragment key={i}>
          {i > 0 && "\n"}
          {line.map((piece, j) =>
            piece.kind === "text" ? (
              <Fragment key={j}>{piece.text}</Fragment>
            ) : (
              <span key={j} data-kind={piece.kind} className={LOOK[piece.kind]}>
                {piece.text}
              </span>
            ),
          )}
        </Fragment>
      ))}
    </pre>
  );
}
