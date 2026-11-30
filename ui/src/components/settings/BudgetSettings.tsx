import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { useState } from "react";

import { getJson, putJson } from "@/api/client";
import type { BudgetDefaults } from "@/api/types";
import { ErrorNote, Loading } from "@/components/Notice";
import { Field, SettingsSection } from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const PATH = "/api/budgets/defaults";

function BudgetForm({ defaults }: { defaults: BudgetDefaults }) {
  const queryClient = useQueryClient();
  const [ticket, setTicket] = useState(String(Number(defaults.ticket)));
  const [agent, setAgent] = useState(String(Number(defaults.agent)));
  const save = useMutation({
    mutationFn: () => putJson<BudgetDefaults>(PATH, { ticket: Number(ticket), agent: Number(agent) }),
    onSuccess: (data) => queryClient.setQueryData(["budget-defaults"], data),
  });
  const money = { type: "number", min: 0.01, max: 10000, step: 0.01, className: "font-mono" } as const;
  return (
    <form
      aria-label="Default budgets"
      className="flex flex-wrap items-end gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <div className="w-40">
        <Field label="Per ticket ($)">
          <Input {...money} value={ticket} onChange={(e) => setTicket(e.target.value)} />
        </Field>
      </div>
      <div className="w-40">
        <Field label="Per agent on a ticket ($)">
          <Input {...money} value={agent} onChange={(e) => setAgent(e.target.value)} />
        </Field>
      </div>
      <Button type="submit" size="sm" variant="outline" disabled={save.isPending}>
        <Save aria-hidden />
        Save budgets
      </Button>
      {save.isSuccess && !save.isPending && <span className="text-muted-foreground text-sm">Saved.</span>}
      {save.isError && <span className="text-tone-danger-fg text-sm">{save.error.message}</span>}
    </form>
  );
}

/** Default spend limits: a ticket or agent that reaches its limit waits in the Inbox. */
export function BudgetSettings() {
  const defaults = useQuery({ queryKey: ["budget-defaults"], queryFn: () => getJson<BudgetDefaults>(PATH) });
  return (
    <SettingsSection
      title="Budgets"
      description="Default spend limits. A ticket or agent that reaches its limit waits for you in the Inbox."
    >
      {defaults.isPending && <Loading label="Loading budgets" />}
      {defaults.isError && (
        <ErrorNote message="Could not load budgets." onRetry={() => void defaults.refetch()} />
      )}
      {defaults.isSuccess && <BudgetForm defaults={defaults.data} />}
    </SettingsSection>
  );
}
