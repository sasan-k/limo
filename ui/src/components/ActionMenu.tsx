import { MoreHorizontal } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import type { LucideIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export type MenuAction = {
  label: string;
  icon: LucideIcon;
  onSelect: () => void;
  disabled?: boolean;
  hint?: string; // why it is disabled, or what it will do
};

function useCloseOnOutside(open: boolean, close: () => void): RefObject<HTMLDivElement | null> {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (box.current && e.target instanceof Node && !box.current.contains(e.target)) close();
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [open, close]);
  return box;
}

function Item({ action: a, close }: { action: MenuAction; close: () => void }) {
  return (
    <button
      type="button"
      role="menuitem"
      disabled={a.disabled}
      title={a.hint}
      onClick={() => {
        close();
        a.onSelect();
      }}
      className={cn(
        "hover:bg-muted flex items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-sm",
        "disabled:text-muted-foreground disabled:hover:bg-transparent",
      )}
    >
      <a.icon aria-hidden className="size-4 shrink-0" />
      <span className="flex flex-col">
        {a.label}
        {a.disabled && a.hint && <span className="text-xs">{a.hint}</span>}
      </span>
    </button>
  );
}

/** A ⋯ button that opens a small menu of actions; a press outside or Escape closes it (Escape does not
 * reach the page behind). */
export function ActionMenu({ label, actions }: { label: string; actions: MenuAction[] }) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const box = useCloseOnOutside(open, close);
  if (actions.length === 0) return null;
  return (
    <div
      ref={box}
      className="relative"
      onKeyDown={(e) => {
        if (e.key !== "Escape" || !open) return;
        e.stopPropagation();
        close();
      }}
    >
      <Button
        size="icon"
        variant="ghost"
        aria-label={label}
        title={label}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <MoreHorizontal aria-hidden />
      </Button>
      {open && (
        <div
          role="menu"
          aria-label={label}
          className="bg-popover text-popover-foreground border-border absolute top-full right-0 z-20 mt-1 flex min-w-56 flex-col rounded-lg border p-1 shadow-lg"
        >
          {actions.map((a) => (
            <Item key={a.label} action={a} close={close} />
          ))}
        </div>
      )}
    </div>
  );
}
