"use client";

import { useRouter } from "next/navigation";
import { createContext, useContext, useMemo } from "react";
import { COOKIE, formatters, type Locale, translate, type Vars } from "./core";

const LocaleContext = createContext<Locale>("fr");

export function I18nProvider({ locale, children }: { locale: Locale; children: React.ReactNode }) {
  return <LocaleContext value={locale}>{children}</LocaleContext>;
}

export const useLocale = () => useContext(LocaleContext);

/** t(texte français, variables) et formatage des nombres et dates dans la langue choisie. */
export function useT() {
  const locale = useLocale();
  return useMemo(() => {
    const t = (fr: string, vars?: Vars) => translate(locale, fr, vars);
    return { t, locale, ...formatters(locale) };
  }, [locale]);
}

export type Translator = ReturnType<typeof useT>;

/** Traducteur français hors composant (calculs sans texte affiché). */
export const FRENCH: Translator = { t: (fr, vars) => translate("fr", fr, vars), locale: "fr", ...formatters("fr") };

export function LanguageSwitch() {
  const { t, locale } = useT();
  const router = useRouter();
  const other: Locale = locale === "fr" ? "en" : "fr";
  return (
    <button
      type="button"
      lang={other}
      className="min-h-9 rounded-md border border-border-input px-2 text-sm sm:px-3"
      onClick={() => {
        document.cookie = `${COOKIE}=${other}; path=/; max-age=31536000; samesite=lax`;
        router.refresh();
      }}
    >
      {t("English")}
    </button>
  );
}
