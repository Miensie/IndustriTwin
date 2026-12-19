import Link from "next/link";
import { Suspense } from "react";

import { getHealth } from "@/lib/api";

async function ApiStatus() {
  const health = await getHealth();
  if (!health) {
    return (
      <p className="text-danger">
        <span aria-hidden="true">✕ </span>API injoignable. Lancez-la avec{" "}
        <code className="font-mono">uv run uvicorn industria_api.main:app</code>
        .
      </p>
    );
  }
  return (
    <p className="text-success">
      <span aria-hidden="true">✓ </span>API opérationnelle · sim-core{" "}
      <span className="font-mono">{health.sim_core_version}</span>
    </p>
  );
}

export default function Home() {
  return (
    <main
      id="contenu"
      className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 px-6 py-24"
    >
      <h1 className="text-3xl font-semibold tracking-tight">INDUSTRIA TWIN</h1>
      <p className="text-text-muted">MODEL. SIMULATE. PREDICT. OPTIMIZE.</p>
      <p className="flex gap-3">
        <Link
          href="/connexion"
          className="rounded-md bg-primary-bg px-4 py-2 font-medium text-on-primary"
        >
          Se connecter
        </Link>
        <Link
          href="/inscription"
          className="rounded-md border border-border-input px-4 py-2 font-medium"
        >
          Créer un compte
        </Link>
      </p>
      <section aria-labelledby="etat" className="rounded-[10px] bg-surface p-4">
        <h2 id="etat" className="mb-2 text-base font-medium">
          État de la plateforme
        </h2>
        <div role="status">
          <Suspense
            fallback={<p className="text-text-muted">Vérification de l’API…</p>}
          >
            <ApiStatus />
          </Suspense>
        </div>
      </section>
    </main>
  );
}
