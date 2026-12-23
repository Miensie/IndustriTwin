"use client";

import { ModelSheet } from "@/components/ModelSheet";
import { ErrorAlert, Loading, Panel } from "@/components/ui";
import { useResource } from "@/lib/client";
import type { ModelCard } from "@/lib/types";
import { useT } from "@/lib/i18n/client";

export default function LibraryPage() {
  const { data: models, error } = useResource<ModelCard[]>("/library/models");
  const { t } = useT();
  return (
    <div className="flex max-w-4xl flex-col gap-6">
      <h1 className="text-2xl font-semibold">{t("Bibliothèque de modèles")}</h1>
      <p className="text-text-muted">
        {t("Modèles simplifiés et documentés, valables dans le domaine indiqué. Ce ne sont ni des simulations CFD ni des modèles certifiés.")}
      </p>
      <ErrorAlert error={error} />
      {!models && !error && <Loading />}
      {models?.map((m) => (
        <Panel key={m.id} title={m.title}>
          <ModelSheet model={m} />
        </Panel>
      ))}
    </div>
  );
}
