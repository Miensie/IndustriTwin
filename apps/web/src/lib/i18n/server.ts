import { cookies, headers } from "next/headers";
import { COOKIE, type Locale, fromAcceptLanguage, translate, type Vars } from "./core";

/** Langue de la requête : cookie choisi par l'utilisateur, sinon celle du navigateur. */
export async function getLocale(): Promise<Locale> {
  const chosen = (await cookies()).get(COOKIE)?.value;
  if (chosen === "fr" || chosen === "en") return chosen;
  return fromAcceptLanguage((await headers()).get("accept-language"));
}

export async function getT() {
  const locale = await getLocale();
  return (fr: string, vars?: Vars) => translate(locale, fr, vars);
}
