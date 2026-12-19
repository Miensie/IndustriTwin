"use client";

import Link from "next/link";
import { useState } from "react";
import {
  Button,
  ErrorAlert,
  Field,
  PasswordInput,
  inputClass,
  useSubmit,
} from "@/components/ui";
import { api } from "@/lib/client";

export default function SignupPage() {
  const { pending, error, run } = useSubmit();
  const [sentTo, setSentTo] = useState<string | null>(null);
  if (sentTo)
    return (
      <div role="status">
        <h1 className="mb-4 text-2xl font-semibold">
          Vérifiez votre boîte de réception
        </h1>
        <p>
          Si l&apos;adresse <strong>{sentTo}</strong> n&apos;a pas encore de
          compte, un lien de confirmation vient d&apos;y être envoyé. Ouvrez-le
          pour activer votre compte.
        </p>
        <p className="mt-4">
          <Link className="text-primary underline" href="/connexion">
            Aller à la connexion
          </Link>
        </p>
      </div>
    );
  return (
    <>
      <h1 className="mb-6 text-2xl font-semibold">Créer un compte</h1>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = Object.fromEntries(new FormData(e.currentTarget));
          void run(async () => {
            await api("/auth/signup", { method: "POST", body: f });
            setSentTo(String(f.email));
          });
        }}
      >
        <ErrorAlert error={error} />
        <Field label="Nom complet">
          {(p) => (
            <input
              {...p}
              name="name"
              autoComplete="name"
              required
              maxLength={200}
              className={inputClass}
            />
          )}
        </Field>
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
        <Field
          label="Nom de votre organisation"
          hint="Entreprise, laboratoire ou équipe. Modifiable plus tard."
        >
          {(p) => (
            <input
              {...p}
              name="organization_name"
              autoComplete="organization"
              required
              maxLength={200}
              className={inputClass}
            />
          )}
        </Field>
        <Field
          label="Mot de passe"
          hint="12 caractères au minimum. Une phrase de passe convient très bien."
        >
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
        <Button type="submit" disabled={pending}>
          {pending ? "Création…" : "Créer mon compte"}
        </Button>
      </form>
      <p className="mt-6 text-sm">
        Déjà inscrit ?{" "}
        <Link className="text-primary underline" href="/connexion">
          Se connecter
        </Link>
      </p>
    </>
  );
}
