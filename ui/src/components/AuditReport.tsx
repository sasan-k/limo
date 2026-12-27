import { Copy } from "lucide-react";
import { useState } from "react";

import { Fold } from "@/components/Fold";
import { RichText } from "@/components/RichText";
import { Button } from "@/components/ui/button";

const AGENT_PART = /^## For an agent\s*$/m;
const YOU_HEAD = /^## For you\s*$/m;

/** An audit report's two parts: what a person reads (title and "## For you") and what an agent acts on
 * ("## For an agent"). A report written before the split is all "for you". */
export function splitAudit(text: string): { you: string; agent: string | null } {
  const at = text.search(AGENT_PART);
  if (at < 0) return { you: text, agent: null };
  const you = text.slice(0, at).replace(YOU_HEAD, "").trim();
  const agent = text.slice(at).replace(AGENT_PART, "").trim();
  return { you, agent };
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () =>
    void navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    });
  return (
    <Button size="sm" variant="outline" onClick={copy} className="self-start">
      <Copy aria-hidden /> {copied ? "Copied" : "Copy for an agent"}
    </Button>
  );
}

/** An audit: the plain part for a person, open; the precise part for an agent folded below, with Copy to hand
 * it to an agent that makes the changes. */
export function AuditReport({ text }: { text: string }) {
  const { you, agent } = splitAudit(text);
  const title = text.startsWith("# ") ? `${text.split("\n")[0]}\n\n` : "";
  return (
    <div data-testid="audit-report" className="flex flex-col gap-3">
      <RichText text={you} className="text-sm leading-relaxed" />
      {agent && (
        <Fold label="for an agent" title="For an agent" note="cause, evidence and the exact changes">
          <CopyButton text={`${title}${agent}`} />
          <RichText text={agent} className="text-sm leading-relaxed" />
        </Fold>
      )}
    </div>
  );
}
