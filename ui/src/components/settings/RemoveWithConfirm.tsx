import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState } from "react";

import { deleteResource } from "@/api/client";
import { Field } from "@/components/settings/SettingsSection";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

/** Remove something that cannot come back: the button asks for its name to be typed first. */
export function RemoveWithConfirm(props: { name: string; what: string; path: string; note: string }) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [typed, setTyped] = useState("");
  const remove = useMutation({
    mutationFn: () => deleteResource(props.path),
    onSuccess: () => void queryClient.invalidateQueries(),
  });
  if (!confirming)
    return (
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-muted-foreground text-xs">{props.note}</p>
        <Button variant="outline" size="sm" onClick={() => setConfirming(true)}>
          <Trash2 aria-hidden />
          Remove {props.what}
        </Button>
      </div>
    );
  return (
    <div className="flex flex-wrap items-end gap-2">
      <div className="w-60">
        <Field label={`Type ${props.name} to confirm`}>
          <Input value={typed} onChange={(e) => setTyped(e.target.value)} />
        </Field>
      </div>
      <Button size="sm" disabled={typed !== props.name || remove.isPending} onClick={() => remove.mutate()}>
        <Trash2 aria-hidden />
        Remove {props.name}
      </Button>
      <Button variant="ghost" size="sm" onClick={() => setConfirming(false)}>
        Cancel
      </Button>
      {remove.isError && <p className="text-tone-danger-fg w-full text-sm">{remove.error.message}</p>}
    </div>
  );
}
