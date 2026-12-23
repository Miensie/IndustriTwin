"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Button,
  ErrorAlert,
  Field,
  PasswordInput,
  inputClass,
  useSubmit,
} from "@/components/ui";
import { api } from "@/lib/client";
import { useT } from "@/lib/i18n/client";

export default function LoginPage() {
  const router = useRouter();
  const { pending, error, run } = useSubmit();
  const { t } = useT();
  return (
    <>
      <h1 className="mb-6 text-2xl font-semibold">{t("Connexion")}</h1>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          void run(async () => {
            await api("/auth/login", {
              method: "POST",
              body: { email: f.get("email"), password: f.get("password") },
            });
            router.push("/projets");
          });
        }}
      >
        <ErrorAlert error={error} />
        <Field label={t("Adresse e-mail")}>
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
        <Field label={t("Mot de passe")}>
          {(p) => (
            <PasswordInput
              {...p}
              name="password"
              autoComplete="current-password"
              required
            />
          )}
        </Field>
        <Button type="submit" disabled={pending}>
          {pending ? t("Connexion…") : t("Se connecter")}
        </Button>
      </form>
      <p className="mt-6 flex flex-col gap-2 text-sm">
        <Link className="text-primary underline" href="/mot-de-passe-oublie">
          {t("Mot de passe oublié ?")}
        </Link>
        <span>
          {t("Pas encore de compte ?")}{" "}
          <Link className="text-primary underline" href="/inscription">
            {t("Créer un compte")}
          </Link>
        </span>
      </p>
    </>
  );
}
