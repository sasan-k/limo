import { ImagePlus, X } from "lucide-react";
import { useRef, useState, type ClipboardEvent, type DragEvent, type RefObject } from "react";

import { Textarea } from "@/components/ui/textarea";

/** A picture pasted (or dropped) into the request, not saved yet: its base64 bytes and a preview URL. */
export type PastedImage = { name: string; data: string; url: string };
/** A request as saved: its text and the new pictures it links to. */
export type RequestDraft = { body: string; images?: { name: string; data: string }[] };

const EXT: Record<string, string> = {
  "image/png": "png",
  "image/jpeg": "jpg",
  "image/gif": "gif",
  "image/webp": "webp",
};
const LINK = /!\[[^\]]*\]\(images\/([A-Za-z0-9][A-Za-z0-9._-]*)\)\n?/g;

/** The image names the request links to (`![…](images/<name>)`), in order. */
export function linkedImages(body: string): string[] {
  return [...new Set([...body.matchAll(LINK)].map((m) => m[1]))];
}

function readImage(file: File, name: string): Promise<PastedImage> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const url = String(reader.result);
      resolve({ name, url, data: url.slice(url.indexOf(",") + 1) });
    };
    reader.onerror = () => reject(reader.error ?? new Error("could not read the image"));
    reader.readAsDataURL(file);
  });
}

/** The pictures of a request draft that are new (pasted since the last save) and still linked. */
export function usePastedImages() {
  const [pasted, setPasted] = useState<Record<string, PastedImage>>({});
  return {
    pasted,
    add: (images: PastedImage[]) =>
      setPasted((old) => ({ ...old, ...Object.fromEntries(images.map((i) => [i.name, i])) })),
    clear: () => setPasted({}),
    /** What to send: the body, with the new pictures it links to (if any). */
    payload: (body: string): RequestDraft => {
      const images = linkedImages(body)
        .map((name) => pasted[name])
        .filter((i): i is PastedImage => i !== undefined)
        .map(({ name, data }) => ({ name, data }));
      return images.length > 0 ? { body, images } : { body };
    },
  };
}

type Props = {
  label: string;
  value: string;
  onChange: (body: string) => void;
  images: ReturnType<typeof usePastedImages>;
  /** URL of a picture saved with the document already (edit), by name. */
  savedUrl?: (name: string) => string;
  placeholder?: string;
};

function Thumbnails(props: {
  names: string[];
  url: (name: string) => string | undefined;
  remove: (n: string) => void;
}) {
  if (props.names.length === 0) return null;
  return (
    <ul aria-label="pictures" className="flex flex-wrap gap-2">
      {props.names.map((name) => {
        const src = props.url(name);
        return (
          <li
            key={name}
            className="bg-muted relative flex flex-col items-center gap-1 rounded-md border p-1.5"
          >
            {src ? (
              <img src={src} alt={name} className="h-24 max-w-40 rounded-sm object-contain" />
            ) : (
              <span className="text-muted-foreground flex h-24 w-32 items-center justify-center text-xs">
                missing
              </span>
            )}
            <span className="text-muted-foreground max-w-40 truncate text-xs">{name}</span>
            <button
              type="button"
              aria-label={`Remove ${name}`}
              className="bg-background hover:bg-accent absolute top-1 right-1 rounded-full border p-0.5"
              onClick={() => props.remove(name)}
            >
              <X className="size-3" aria-hidden />
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** `value` with links to `names` put in place of its selection [at, end), each on a line of its own. */
function withLinks(value: string, at: number, end: number, names: string[]): string {
  const links = names.map((n) => `![${n}](images/${n})`).join("\n");
  const before = value.slice(0, at);
  const sep = before === "" || before.endsWith("\n") ? "" : "\n";
  return `${before}${sep}${links}\n${value.slice(end)}`;
}

function pictureName(file: File, i: number): string {
  const stamp = new Date().toISOString().replace(/[-:T]/g, "").slice(0, 14);
  return `screenshot-${stamp}-${Math.random().toString(36).slice(2, 6)}${i}.${EXT[file.type]}`;
}

/** Paste and drop handlers that read the pictures, keep them and link them at the cursor. */
function usePictureInput(props: Props, ref: RefObject<HTMLTextAreaElement | null>) {
  const [error, setError] = useState<string | null>(null);
  const take = (files: File[], e: { preventDefault: () => void }) => {
    const images = files.filter((f) => EXT[f.type] !== undefined);
    if (images.length === 0) return;
    e.preventDefault();
    const at = ref.current?.selectionStart ?? props.value.length;
    const end = ref.current?.selectionEnd ?? at;
    Promise.all(images.map((f, i) => readImage(f, pictureName(f, i))))
      .then((read) => {
        props.images.add(read);
        props.onChange(
          withLinks(
            props.value,
            at,
            end,
            read.map((i) => i.name),
          ),
        );
        setError(null);
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "could not read the image"));
  };
  return {
    error,
    onPaste: (e: ClipboardEvent<HTMLTextAreaElement>) => take([...e.clipboardData.files], e),
    onDrop: (e: DragEvent<HTMLTextAreaElement>) => take([...e.dataTransfer.files], e),
  };
}

/** The request's text box: paste or drop a screenshot and it is linked at the cursor and shown below. */
export function RequestEditor(props: Props) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const { error, onPaste, onDrop } = usePictureInput(props, ref);
  const remove = (name: string) =>
    props.onChange(props.value.replace(LINK, (m: string, n: string) => (n === name ? "" : m)));
  const url = (name: string) => props.images.pasted[name]?.url ?? props.savedUrl?.(name);

  return (
    <div className="flex flex-col gap-2">
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        {props.label}
        <Textarea
          ref={ref}
          className="min-h-56"
          placeholder={props.placeholder}
          value={props.value}
          maxLength={200_000}
          onChange={(e) => props.onChange(e.target.value)}
          onPaste={onPaste}
          onDrop={onDrop}
        />
      </label>
      <span className="text-muted-foreground flex items-center gap-1.5 text-xs">
        <ImagePlus className="size-3.5" aria-hidden />
        Paste or drop screenshots into the text; spec and the tickets see them.
      </span>
      {error && <span className="text-tone-danger-fg text-sm">{error}</span>}
      <Thumbnails names={linkedImages(props.value)} url={url} remove={remove} />
    </div>
  );
}

/** The pictures pasted into the request; each opens full size. */
export function RequestImages(props: { names: string[]; url: (name: string) => string }) {
  if (props.names.length === 0) return null;
  return (
    <ul aria-label="request pictures" className="flex flex-wrap gap-3">
      {props.names.map((name) => (
        <li key={name}>
          <a href={props.url(name)} target="_blank" rel="noreferrer" className="flex flex-col gap-1">
            <img
              src={props.url(name)}
              alt={name}
              className="bg-muted max-h-64 max-w-md rounded-md border object-contain"
            />
            <span className="text-muted-foreground text-xs">{name}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}
