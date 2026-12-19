"use client";

import { useState } from "react";
import {
  Button,
  ErrorAlert,
  Field,
  inputClass,
  useSubmit,
} from "@/components/ui";
import { api } from "@/lib/client";

export default function ForgotPasswordPage() {
  const { pending, error, run } = useSubmit();
  const [sent, setSent] = useState(false);
  return (
    <>
      <h1 className="mb-6 text-2xl font-semibold">Mot de passe oublié</h1>
      {sent ? (
        <p role="status">
          Si un compte existe pour cette adresse, un lien de réinitialisation
          vient d&apos;y être envoyé.
        </p>
      ) : (
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            const email = new FormData(e.currentTarget).get("email");
            void run(async () => {
              await api("/auth/password-reset/request", {
                method: "POST",
                body: { email },
              });
              setSent(true);
            });
          }}
        >
          <ErrorAlert error={error} />
          <Field label="Adresse e-mail">
            {(p) => (
              <input
                {...p}
                name="email"
                type="email"
                autoComplete="email"
                required
                className={inputClass}
              />
            )}
          </Field>
          <Button type="submit" disabled={pending}>
            Recevoir un lien
          </Button>
        </form>
      )}
    </>
  );
}
