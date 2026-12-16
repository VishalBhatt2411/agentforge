"use client";

import { useState, type FormEvent } from "react";
import { z } from "zod";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/form";
import { api, run } from "@/lib/api/client";
import { fieldErrorMap } from "@/lib/api/errors";
import { useApiMutation } from "@/lib/api/hooks";
import type { Client } from "@/lib/api/types";

const schema = z.object({ name: z.string().trim().min(2, "Use at least 2 characters.").max(200), notes: z.string().trim().max(4000, "At most 4000 characters.") });

export function ClientFormDialog({ client, open, onOpenChange, onSaved }: { client?: Client; open: boolean; onOpenChange: (o: boolean) => void; onSaved?: (c: Client) => void }) {
  const [name, setName] = useState(client?.name ?? "");
  const [notes, setNotes] = useState(client?.notes ?? "");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const save = useApiMutation(
    (v: { name: string; notes: string }, idem) =>
      client
        ? run(api.PATCH("/api/v1/clients/{client_id}", { params: { path: { client_id: client.id } }, body: { name: v.name, notes: v.notes || null }, headers: { "Idempotency-Key": idem } }))
        : run(api.POST("/api/v1/clients", { body: { name: v.name, notes: v.notes || null }, headers: { "Idempotency-Key": idem } })),
    {
      toastError: false,
      success: client ? "Client updated" : "Client created",
      invalidate: ["clients", "dashboard"],
      onSuccess: (c) => {
        onOpenChange(false);
        onSaved?.(c);
      },
    },
  );

  function submit(e: FormEvent) {
    e.preventDefault();
    const parsed = schema.safeParse({ name, notes });
    if (!parsed.success) {
      const m: Record<string, string> = {};
      for (const i of parsed.error.issues) m[String(i.path[0])] ??= i.message;
      setErrors(m);
      return;
    }
    setErrors({});
    save.mutate(parsed.data, { onError: (err) => setErrors(fieldErrorMap(err)) });
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o);
        if (!o) save.reset();
      }}
      title={client ? "Edit client" : "New client"}
      description="A client is the company you are implementing Agentforce for."
      dismissible={!save.isPending}
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={save.isPending}>
            Cancel
          </Button>
          <Button type="submit" form="client-form" variant="primary" loading={save.isPending}>
            {client ? "Save changes" : "Create client"}
          </Button>
        </>
      }
    >
      <form id="client-form" onSubmit={submit} noValidate className="space-y-4">
        <Field label="Client name" required error={errors["name"]}>
          {(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} autoFocus />}
        </Field>
        <Field label="Notes" hint="Optional. Internal notes about the engagement." error={errors["notes"]}>
          {(p) => <Textarea {...p} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={4000} />}
        </Field>
        <ApiErrorPanel error={save.error} title={client ? "Could not update the client" : "Could not create the client"} />
      </form>
    </Dialog>
  );
}
