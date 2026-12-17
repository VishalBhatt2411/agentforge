"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { z } from "zod";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { Alert } from "@/components/ui/alert";
import { Button, LinkButton } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/form";
import { assertOk } from "@/lib/api/client";
import { fieldErrorMap, toApiError } from "@/lib/api/errors";

const schema = z.object({ email: z.string().trim().pipe(z.email("Enter a valid email address.")), name: z.string().trim().min(1, "Enter your name.").max(120) });

export function LoginForm({
  next,
  hasOidc,
  hasDev,
  errorMessage,
  notice,
}: {
  next: string;
  hasOidc: boolean;
  hasDev: boolean;
  errorMessage?: string;
  notice?: string;
}) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const parsed = schema.safeParse({ email, name });
    if (!parsed.success) {
      const m: Record<string, string> = {};
      for (const i of parsed.error.issues) m[String(i.path[0])] ??= i.message;
      setErrors(m);
      return;
    }
    setErrors({});
    setPending(true);
    try {
      // Same-origin route handler; mints a dev token server-side and sets the httpOnly cookie. No token reaches JS.
      const res = await proxyFetchLogin(parsed.data);
      await assertOk(res);
      router.replace(next);
      router.refresh();
    } catch (err) {
      const apiErr = toApiError(err);
      setErrors(fieldErrorMap(apiErr));
      setError(apiErr);
      setPending(false);
    }
  }

  return (
    <Card>
      <CardBody className="space-y-5 p-6">
        {notice ? (
          <Alert tone="info" live>
            {notice}
          </Alert>
        ) : null}
        {errorMessage ? (
          <Alert tone="danger" live>
            {errorMessage}
          </Alert>
        ) : null}
        {hasOidc ? (
          <LinkButton variant="primary" size="lg" className="w-full" href={`/api/auth/login?next=${encodeURIComponent(next)}`} prefetch={false}>
            Continue with single sign-on
          </LinkButton>
        ) : null}
        {hasOidc && hasDev ? <p className="text-center text-xs text-faint">or</p> : null}
        {hasDev ? (
          <form onSubmit={(e) => void submit(e)} noValidate className="space-y-4" aria-label="Local development sign-in">
            <Alert tone="warning">
              Local development sign-in. Requires the API to run with <code>ENVIRONMENT=local</code> and <code>DEV_AUTH_ENABLED=true</code>.
            </Alert>
            <Field label="Email" required error={errors["email"]}>
              {(p) => <Input {...p} type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />}
            </Field>
            <Field label="Display name" required error={errors["name"]}>
              {(p) => <Input {...p} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Ada Lovelace" />}
            </Field>
            <ApiErrorPanel error={error} title="Could not sign in" />
            <Button type="submit" variant="primary" size="lg" className="w-full" loading={pending}>
              Sign in
            </Button>
            <p role="status" className="sr-only">
              {pending ? "Signing in…" : ""}
            </p>
          </form>
        ) : null}
        {!hasOidc && !hasDev ? (
          <Alert tone="danger" title="No sign-in method is configured">
            Set the OIDC_* variables, or enable local development sign-in (ENABLE_DEV_LOGIN=true, non-production only). See README.
          </Alert>
        ) : null}
      </CardBody>
    </Card>
  );
}

function proxyFetchLogin(data: { email: string; name: string }): Promise<Response> {
  return fetch("/api/dev-login", {
    method: "POST",
    headers: { "content-type": "application/json", "X-Requested-With": "agentforge" },
    body: JSON.stringify(data),
    credentials: "same-origin",
  });
}

