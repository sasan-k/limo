import { EngineSwitch } from "@/components/EngineSwitch";

/** Turns the Docs agent on or off: while on, the user guide follows each change before its MR. Read live by the
 * engine; on by default. */
export function DocsSwitch() {
  return (
    <EngineSwitch
      path="/api/docs-agent"
      label="Docs"
      title="Before the MR, update the project's user guide when the change affects it"
    />
  );
}
