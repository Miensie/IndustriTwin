"use client";

import { useState } from "react";
import { Equation } from "@/components/Equation";
import { Field, inputClass } from "@/components/ui";
import { FRENCH, type Translator, useT } from "@/lib/i18n/client";
import type { ValueSource, Variable } from "@/lib/types";

export type Draft = Record<string, string>;

export const toDraft = (values: Record<string, number>): Draft =>
  Object.fromEntries(Object.entries(values).map(([k, v]) => [k, String(v)]));

/** Lit une saisie numérique ; la virgule décimale est acceptée. */
export const parse = (s: string) =>
  s.trim() === "" ? NaN : Number(s.trim().replace(",", "."));

/** Mêmes contrôles que sim-core (bornes physiques) ; le serveur reste l'arbitre final. */
export function check(
  v: Variable,
  raw: string,
  { t, fmt }: Translator = FRENCH,
): { error?: string; warning?: string } {
  const x = parse(raw);
  if (!Number.isFinite(x))
    return { error: t("Saisissez un nombre (par exemple 1200 ou 0,5).") };
  const [lo, hi] = v.bounds;
  if ((lo !== null && x < lo) || (hi !== null && x > hi))
    return {
      error: t("Valeur physiquement impossible : attendu entre {lo} et {hi} {unit}.", {
        lo: fmt(lo ?? -Infinity),
        hi: fmt(hi ?? Infinity),
        unit: v.unit,
      }),
    };
  if (v.valid_range && (x < v.valid_range[0] || x > v.valid_range[1]))
    return {
      warning: t(
        "Hors du domaine validé [{lo}, {hi}] {unit} : le calcul reste possible, mais le résultat n'est pas garanti.",
        { lo: fmt(v.valid_range[0]), hi: fmt(v.valid_range[1]), unit: v.unit },
      ),
    };
  return {};
}

function sourceHint(s: ValueSource, { t }: Translator): string {
  switch (s.source) {
    case "illustrative":
      return t("Valeur par défaut illustrative : remplacez-la par la vôtre.");
    case "user":
      return t("Source enregistrée : saisie utilisateur.");
    case "assumption":
      return t("Hypothèse : {ref}", { ref: s.reference });
    case "material_db":
      return t("Base de matériaux : {ref}", { ref: s.reference });
    case "dataset":
      return t("Identifiée sur le jeu de données {ref}", { ref: s.reference });
  }
}

export function parseDraft(draft: Draft): Record<string, number> {
  return Object.fromEntries(
    Object.entries(draft).map(([k, s]) => [k, parse(s)]),
  );
}

/** Champs « valeur + unité » ; la vérification s'affiche à la sortie du champ, jamais à chaque frappe. */
export function QuantityFields({
  variables,
  draft,
  onChange,
  sources,
}: {
  variables: Variable[];
  draft: Draft;
  onChange: (draft: Draft) => void;
  /** Sources enregistrées de la version affichée, si elle existe. */
  sources?: Record<string, ValueSource>;
}) {
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const tr = useT();
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {variables.map((v) => {
        const { error, warning } = touched[v.name]
          ? check(v, draft[v.name] ?? "", tr)
          : {};
        return (
          <Field
            key={v.name}
            label={
              <>
                {v.description} (
                {/* Le symbole est visuel ; le nom de la variable donne un nom accessible stable. */}
                <span aria-hidden="true">
                  <Equation tex={v.symbol} display={false} />
                </span>
                <span className="sr-only">{v.name}</span>)
              </>
            }
            hint={
              warning ??
              (sources?.[v.name]
                ? sourceHint(sources[v.name], tr)
                : v.illustrative_default
                  ? tr.t("Valeur par défaut illustrative : remplacez-la par la vôtre.")
                  : undefined)
            }
            error={error}
          >
            {(p) => (
              <div className="flex items-center gap-2">
                <input
                  {...p}
                  name={v.name}
                  inputMode="decimal"
                  autoComplete="off"
                  className={`${inputClass} tabular`}
                  value={draft[v.name] ?? ""}
                  onChange={(e) =>
                    onChange({ ...draft, [v.name]: e.target.value })
                  }
                  onBlur={() => setTouched({ ...touched, [v.name]: true })}
                />
                <span className="min-w-16 font-mono text-xs text-text-muted">
                  {v.unit}
                </span>
              </div>
            )}
          </Field>
        );
      })}
    </div>
  );
}

/** Vrai si toutes les valeurs passent les bornes physiques. */
export const draftIsValid = (variables: Variable[], draft: Draft) =>
  variables.every((v) => !check(v, draft[v.name] ?? "").error);
