"use client";

import { useState, type ReactNode } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { Button, type ButtonVariant } from "./button";
import { Dialog } from "./dialog";
import { Field, Input, Textarea } from "./form";

/**
 * Generic confirmation. Optional typed confirmation (user must type `typedConfirmation` exactly) and optional reason
 * (min length enforced client-side for UX only; the server is authoritative).
 */
export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  confirmLabel,
  variant = "primary",
  pending = false,
  error,
  typedConfirmation,
  reasonLabel,
  reasonMinLength = 3,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  children?: ReactNode;
  confirmLabel: string;
  variant?: ButtonVariant;
  pending?: boolean;
  error?: unknown;
  typedConfirmation?: string;
  reasonLabel?: string;
  reasonMinLength?: number;
  onConfirm: (reason: string) => void;
}) {
  const [typed, setTyped] = useState("");
  const [reason, setReason] = useState("");
  const typedOk = typedConfirmation === undefined || typed.trim() === typedConfirmation;
  const reasonOk = reasonLabel === undefined || reason.trim().length >= reasonMinLength;

  function handleOpenChange(next: boolean) {
    if (!next) {
      setTyped("");
      setReason("");
    }
    onOpenChange(next);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={handleOpenChange}
      title={title}
      description={description}
      dismissible={!pending}
      footer={
        <>
          <Button variant="ghost" onClick={() => handleOpenChange(false)} disabled={pending}>
            Cancel
          </Button>
          <Button variant={variant} loading={pending} disabled={!typedOk || !reasonOk} onClick={() => onConfirm(reason.trim())}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      {children}
      {reasonLabel ? (
        <Field label={reasonLabel} required hint={`At least ${reasonMinLength} characters.`}>
          {(p) => <Textarea {...p} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} rows={3} />}
        </Field>
      ) : null}
      {typedConfirmation !== undefined ? (
        <Field
          label={`Type “${typedConfirmation}” to confirm`}
          required
        >
          {(p) => (
            <Input {...p} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} />
          )}
        </Field>
      ) : null}
      <ApiErrorPanel error={error} />
    </Dialog>
  );
}
