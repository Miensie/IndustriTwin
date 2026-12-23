// Traduction de l'interface. Le texte français est la clé (comme gettext) : un texte sans
// traduction s'affiche en français plutôt que vide. scripts/check-i18n.mjs vérifie en CI que
// chaque clé passée à t() a sa traduction anglaise.

import { EN } from "./en";

export type Locale = "fr" | "en";
export const LOCALES: Locale[] = ["fr", "en"];
export const COOKIE = "lang";

export type Vars = Record<string, string | number>;

/** Marque un texte à traduire plus tard (constantes hors composant), puis t(constante). */
export const msg = (fr: string) => fr;

/** Langue de la page, hors composant React (navigateur uniquement). */
export const pageLocale = (): Locale =>
  typeof document !== "undefined" && document.documentElement.lang === "en" ? "en" : "fr";

export function translate(locale: Locale, fr: string, vars?: Vars): string {
  const text = locale === "en" ? (EN[fr] ?? fr) : fr;
  return vars ? text.replace(/\{(\w+)\}/g, (m, k: string) => String(vars[k] ?? m)) : text;
}

const TAG: Record<Locale, string> = { fr: "fr-FR", en: "en-GB" };

export function formatters(locale: Locale) {
  const number = new Intl.NumberFormat(TAG[locale], { maximumSignificantDigits: 6 });
  const date = new Intl.DateTimeFormat(TAG[locale], { dateStyle: "medium", timeStyle: "short" });
  return {
    fmt: (x: number) => number.format(x),
    fmtDate: (iso: string) => date.format(new Date(iso)),
  };
}

/** Langue d'un en-tête Accept-Language : l'anglais s'il passe avant le français. */
export function fromAcceptLanguage(header: string | null): Locale {
  for (const part of (header ?? "").split(",")) {
    const tag = part.trim().slice(0, 2).toLowerCase();
    if (tag === "fr" || tag === "en") return tag;
  }
  return "fr";
}
