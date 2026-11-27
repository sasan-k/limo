/** Architecture gets its own page; what it shows and which buttons it has is still to be decided. */
export function ArchitecturePage() {
  return (
    <section aria-label="architecture" className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">Architecture</h2>
      <p className="text-muted-foreground text-sm">
        The architecture agent runs only from this page. Its controls are coming next.
      </p>
    </section>
  );
}
