"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import {
  Button,
  ErrorAlert,
  Field,
  PasswordInput,
  useSubmit,
} from "@/components/ui";
import { api } from "@/lib/client";
import { useT } from "@/lib/i18n/client";

export default function ResetPasswordPage() {
  const token = useSearchParams().get("token") ?? "";
  const { pending, error, run } = useSubmit();
  const { t } = useT();
  const [done, setDone] = useState(false);
  return (
    <>
      <h1 className="mb-6 text-2xl font-semibold">{t("Nouveau mot de passe")}</h1>
      {done ? (
        <p role="status">
          {t("Mot de passe modifié.")}{" "}
          <Link className="text-primary underline" href="/connexion">
            {t("Se connecter")}
          </Link>
        </p>
      ) : (
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            const password = new FormData(e.currentTarget).get("password");
            void run(async () => {
              await api("/auth/password-reset/confirm", {
                method: "POST",
                body: { token, password },
              });
              setDone(true);
            });
          }}
        >
          <ErrorAlert error={error} />
          <Field label={t("Nouveau mot de passe")} hint={t("12 caractères au minimum.")}>
            {(p) => (
              <PasswordInput
                {...p}
                name="password"
                autoComplete="new-password"
                required
                minLength={12}
                maxLength={128}
              />
            )}
          </Field>
          <Button type="submit" disabled={pending || !token}>
            {t("Enregistrer")}
          </Button>
        </form>
      )}
    </>
  );
}
