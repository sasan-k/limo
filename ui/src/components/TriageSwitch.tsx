import { EngineSwitch } from "@/components/EngineSwitch";

/** Turns triage on or off: while on, new MR feedback, a fix pass's questions and a stalled MR go to the
 * triage judge and the resolver before any person. Read live by the engine; on by default. */
export function TriageSwitch() {
  return (
    <EngineSwitch
      path="/api/triage"
      label="Triage"
      title="New MR feedback, a fix pass's questions and a stalled MR go to triage and the resolver before you"
    />
  );
}
