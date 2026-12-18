import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getJson, putJson } from "@/api/client";
import { Button } from "@/components/ui/button";

/** An engine on/off switch at `path` (GET and PUT `{enabled}`), shown as "<label>: On/Off". */
export function EngineSwitch({ path, label, title }: { path: string; label: string; title: string }) {
  const queryClient = useQueryClient();
  const key = ["engine-switch", path];
  const state = useQuery({ queryKey: key, queryFn: () => getJson<{ enabled: boolean }>(path) });
  const toggle = useMutation({
    mutationFn: (enabled: boolean) => putJson<{ enabled: boolean }>(path, { enabled }),
    onSuccess: (data) => queryClient.setQueryData(key, data),
  });
  const on = state.data?.enabled === true;
  return (
    <SwitchButton
      on={on}
      text={`${label}: ${on ? "On" : "Off"}`}
      title={title}
      error={toggle.isError ? toggle.error.message : null}
      disabled={!state.isSuccess || toggle.isPending}
      onToggle={() => toggle.mutate(!on)}
    />
  );
}

/** A pressed/unpressed header button with the error of its last change beside it. */
export function SwitchButton(props: {
  on: boolean;
  text: string;
  title: string;
  error: string | null;
  disabled: boolean;
  onToggle: () => void;
}) {
  return (
    <div className="flex items-center gap-2">
      {props.error && <span className="text-tone-danger-fg text-sm">{props.error}</span>}
      <Button
        variant={props.on ? "default" : "outline"}
        size="sm"
        aria-pressed={props.on}
        title={props.title}
        disabled={props.disabled}
        onClick={props.onToggle}
      >
        {props.text}
      </Button>
    </div>
  );
}
