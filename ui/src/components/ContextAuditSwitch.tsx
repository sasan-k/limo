import { EngineSwitch } from "@/components/EngineSwitch";

/** Turns the context audit on or off: while on, every agent session's transcript is recorded (ADR-22). */
export function ContextAuditSwitch() {
  return (
    <EngineSwitch
      path="/api/context-audit"
      label="Context audit"
      title="Record each agent session's full context, to see what fills it (run details › Context)"
    />
  );
}
