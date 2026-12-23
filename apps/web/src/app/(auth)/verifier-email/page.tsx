"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { Button, ErrorAlert, useSubmit } from "@/components/ui";
import { api } from "@/lib/client";
import { useT } from "@/lib/i18n/client";

export default function VerifyEmailPage() {
  const token = useSearchParams().get("token") ?? "";
  const { pending, error, run } = useSubmit();
  const { t } = useT();
  const [done, setDone] = useState(false);
  return (
    <>
      <h1 className="mb-6 text-2xl font-semibold">
        {t("Confirmer votre adresse e-mail")}
      </h1>
      {done ? (
        <p role="status">
          {t("Adresse confirmée.")}{" "}
          <Link className="text-primary underline" href="/connexion">
            {t("Se connecter")}
          </Link>
        </p>
      ) : (
        <div className="flex flex-col gap-4">
          <ErrorAlert error={error} />
          {/* Un bouton plutôt qu'un envoi automatique : les antivirus de messagerie ouvrent les liens. */}
          <Button
            disabled={pending || !token}
            onClick={() =>
              void run(async () => {
                await api("/auth/verify-email", {
                  method: "POST",
                  body: { token },
                });
                setDone(true);
              })
            }
          >
            {t("Confirmer mon adresse")}
          </Button>
          {!token && (
            <p className="text-danger">
              {t("Le lien est incomplet : ouvrez-le à nouveau depuis l'e-mail.")}
            </p>
          )}
        </div>
      )}
    </>
  );
}
