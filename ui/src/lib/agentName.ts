/** An agent's name as shown; the places that show it capitalize it, which leaves "QA" as it is. */
export const agentName = (agent: string): string => (agent === "qa" ? "QA" : agent);
