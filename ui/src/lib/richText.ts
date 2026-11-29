/** Line-by-line highlighting for the plain texts agents write: Gherkin scenarios and Markdown (plans, reports,
 * context docs). Pure: returns styled pieces; `RichText` renders them. Colors are identity hues, never status tones. */

export type Kind =
  | "tag" // @SC-93 @REQ-80
  | "keyword" // Scenario:, Feature:, Background:
  | "title" // the text after a Scenario: keyword, or a heading
  | "step" // Given / When / Then / And / But
  | "quoted" // "TKT-1"
  | "heading" // # Heading
  | "marker" // - or 1. at a list start
  | "id" // TKT-12, REQ-80, ADR-19, STEP-8 ...
  | "code" // `inline code`
  | "strong" // **bold**
  | "key" // front-matter key / bold label before a colon
  | "comment" // # in Gherkin, <!-- --> in Markdown
  | "text";

export type Piece = { kind: Kind; text: string };
export type Line = Piece[];

const GHERKIN_HINT = /^\s*(Feature|Scenario|Scenario Outline|Background|Examples):/m;
const KEYWORD = /^(\s*)(Feature|Scenario Outline|Scenario|Background|Examples|Rule):(.*)$/;
const STEP = /^(\s*)(Given|When|Then|And|But)\b(.*)$/;
const HEADING = /^(#{1,6} )(.*)$/;
const MARKER = /^(\s*)([-*] |\d+\. )(.*)$/;
const FRONT_KEY = /^([a-z_]+)(:)(.*)$/;
/** Inline tokens, in priority order: code, bold, quoted string, tag, id. */
const INLINE = /(`[^`]+`)|(\*\*[^*]+\*\*)|("[^"\n]*")|(@[A-Za-z]+-\d+)|(\b(?:[A-Z]{2,5})-\d+(?:\.\d+)?\b)/g;

export function isGherkin(text: string): boolean {
  return GHERKIN_HINT.test(text);
}

function inlineKind(m: RegExpExecArray): Kind {
  if (m[1]) return "code";
  if (m[2]) return "strong";
  if (m[3]) return "quoted";
  return m[4] ? "tag" : "id";
}

/** Split running text into plain pieces and inline tokens; `base` styles the plain parts. */
export function inline(text: string, base: Kind = "text"): Line {
  const out: Line = [];
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) out.push({ kind: base, text: text.slice(last, m.index) });
    const kind = inlineKind(m as RegExpExecArray);
    const raw = m[0];
    out.push({
      kind,
      text: kind === "code" || kind === "strong" ? raw.replace(/^(`|\*\*)|(`|\*\*)$/g, "") : raw,
    });
    last = m.index + raw.length;
  }
  if (last < text.length) out.push({ kind: base, text: text.slice(last) });
  return out;
}

function gherkinLine(line: string): Line {
  const trimmed = line.trim();
  if (trimmed.startsWith("@")) return inline(line);
  if (trimmed.startsWith("#")) return [{ kind: "comment", text: line }];
  const kw = KEYWORD.exec(line);
  if (kw)
    return [
      { kind: "text", text: kw[1]! },
      { kind: "keyword", text: `${kw[2]}:` },
      ...inline(kw[3]!, "title"),
    ];
  const step = STEP.exec(line);
  if (step) return [{ kind: "text", text: step[1]! }, { kind: "step", text: step[2]! }, ...inline(step[3]!)];
  return inline(line);
}

function markdownLine(line: string, inFront: boolean): Line {
  if (/^\s*<!--.*-->\s*$/.test(line)) return [{ kind: "comment", text: line }];
  const heading = HEADING.exec(line);
  if (heading) return [{ kind: "heading", text: heading[1]! }, ...inline(heading[2]!, "heading")];
  const front = inFront ? FRONT_KEY.exec(line) : null;
  if (front) return [{ kind: "key", text: front[1]! + front[2]! }, ...inline(front[3]!)];
  const marker = MARKER.exec(line);
  if (marker)
    return [{ kind: "text", text: marker[1]! }, { kind: "marker", text: marker[2]! }, ...inline(marker[3]!)];
  return inline(line);
}

/** Every line of `text` as styled pieces; Gherkin when it has a Feature/Scenario keyword, else Markdown. */
export function highlight(text: string): Line[] {
  const lines = text.split("\n");
  if (isGherkin(text)) return lines.map(gherkinLine);
  let fence = 0; // front matter: between the first two `---` lines at the top
  return lines.map((line, i) => {
    if (line === "---" && (i === 0 || fence === 1)) {
      fence += 1;
      return [{ kind: "comment", text: line }];
    }
    return markdownLine(line, fence === 1);
  });
}
