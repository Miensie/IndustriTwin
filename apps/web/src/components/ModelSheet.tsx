"use client";

import { Equation } from "@/components/Equation";
import { useT } from "@/lib/i18n/client";
import type { ModelCard } from "@/lib/types";

/** Fiche scientifique d'un modèle : équations, hypothèses, limites, références. */
export function ModelSheet({
  model,
  headingLevel = 3,
}: {
  model: ModelCard;
  headingLevel?: 2 | 3;
}) {
  const H = `h${headingLevel}` as "h2" | "h3";
  const { t } = useT();
  return (
    <div className="flex flex-col gap-4 text-sm">
      <p>{model.summary}</p>
      <div>
        <H className="mb-1 font-semibold">{t("Équations")}</H>
        {model.equations.map((eq, i) => (
          // Focalisable : une équation plus large que l'écran se fait défiler au clavier.
          <div
            key={eq}
            role="group"
            aria-label={t("Équation {n}", { n: i + 1 })}
            tabIndex={0}
            className="overflow-x-auto py-1"
          >
            <Equation tex={eq} />
          </div>
        ))}
      </div>
      <List title={t("Hypothèses")} items={model.assumptions} H={H} />
      <List title={t("Limites")} items={model.limits} H={H} />
      <List title={t("Références")} items={model.references} H={H} />
      <p className="text-xs text-text-muted">
        {t("Modèle")} <span className="font-mono">{model.id}</span>, version {model.version}.
      </p>
    </div>
  );
}

function List({
  title,
  items,
  H,
}: {
  title: string;
  items: string[];
  H: "h2" | "h3";
}) {
  return (
    <div>
      <H className="mb-1 font-semibold">{title}</H>
      <ul className="list-disc space-y-1 pl-5">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}
