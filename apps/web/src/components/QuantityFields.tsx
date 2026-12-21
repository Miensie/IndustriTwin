"use client";

import { useState } from "react";
import { Equation } from "@/components/Equation";
import { Field, inputClass } from "@/components/ui";
import { fmt } from "@/lib/client";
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
): { error?: string; warning?: string } {
  const x = parse(raw);
  if (!Number.isFinite(x))
    return { error: "Saisissez un nombre (par exemple 1200 ou 0,5)." };
  const [lo, hi] = v.bounds;
  if ((lo !== null && x < lo) || (hi !== null && x > hi))
    return {
      error: `Valeur physiquement impossible : attendu entre ${fmt(lo ?? -Infinity)} et ${fmt(hi ?? Infinity)} ${v.unit}.`,
    };
  if (v.valid_range && (x < v.valid_range[0] || x > v.valid_range[1]))
    return {
      warning: `Hors du domaine validé [${fmt(v.valid_range[0])}, ${fmt(v.valid_range[1])}] ${v.unit} : le calcul reste possible, mais le résultat n'est pas garanti.`,
    };
  return {};
}

function sourceHint(s: ValueSource): string {
  switch (s.source) {
    case "illustrative":
      return "Valeur par défaut illustrative : remplacez-la par la vôtre.";
    case "user":
      return "Source enregistrée : saisie utilisateur.";
    case "assumption":
      return `Hypothèse : ${s.reference}`;
    case "material_db":
      return `Base de matériaux : ${s.reference}`;
    case "dataset":
      return `Identifiée sur le jeu de données ${s.reference}`;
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
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {variables.map((v) => {
        const { error, warning } = touched[v.name]
          ? check(v, draft[v.name] ?? "")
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
                ? sourceHint(sources[v.name])
                : v.illustrative_default
                  ? "Valeur par défaut illustrative : remplacez-la par la vôtre."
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
