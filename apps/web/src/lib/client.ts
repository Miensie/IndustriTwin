"use client";

import { useCallback, useEffect, useState } from "react";
import { msg, pageLocale, translate, type Vars } from "@/lib/i18n/core";
import type { RunDetail, Variable } from "@/lib/types";

const tr = (fr: string, vars?: Vars) => translate(pageLocale(), fr, vars);

/** Erreur de l'API, avec la liste des problèmes de saisie quand il y en a. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly problems: string[] = [],
  ) {
    super(message);
  }
}

type Detail =
  | string
  | { message: string; problems: string[] }
  | { loc: unknown[]; msg: string }[];

function toError(status: number, detail: Detail | undefined): ApiError {
  if (typeof detail === "string") return new ApiError(status, detail);
  if (Array.isArray(detail))
    return new ApiError(
      status,
      tr("Certains champs sont invalides."),
      detail.map((d) => d.msg),
    );
  if (detail) return new ApiError(status, detail.message, detail.problems);
  return new ApiError(
    status,
    tr("Erreur inattendue du serveur ({status}). Réessayez.", { status }),
  );
}

export async function api<T = void>(
  path: string,
  init: { method?: string; body?: unknown } = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: init.method ?? "GET",
      credentials: "same-origin",
      // En-tête exigé par l'API sur les méthodes non sûres (protection CSRF).
      headers: {
        "X-Requested-With": "industria",
        "Content-Type": "application/json",
        // Messages de l'API dans la langue de la page.
        "Accept-Language": pageLocale(),
      },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    throw new ApiError(
      0,
      tr("Le serveur est injoignable. Vérifiez votre connexion et réessayez."),
    );
  }
  if (response.status === 401 && !path.startsWith("/auth/")) {
    // Hors d'un composant React : pas de routeur ; un rechargement complet vide aussi l'état.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign("/connexion");
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as {
      detail?: Detail;
    };
    throw toError(response.status, body.detail);
  }
  if (response.status === 204 || response.status === 202) {
    const text = await response.text();
    return (text ? JSON.parse(text) : undefined) as T;
  }
  return (await response.json()) as T;
}

/** Charge une ressource de l'API ; `reload` la relit sans vider l'affichage. */
export function useResource<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const reload = useCallback(async () => {
    if (path === null) return;
    try {
      setData(await api<T>(path));
      setError(null);
    } catch (e) {
      setError(e as ApiError);
    }
  }, [path]);
  useEffect(() => {
    if (path === null) return;
    let alive = true;
    api<T>(path).then(
      (d) => alive && (setData(d), setError(null)),
      (e: ApiError) => alive && setError(e),
    );
    return () => {
      alive = false;
    };
  }, [path]);
  return { data, error, reload };
}

export const SECTORS: Record<string, string> = {
  plastics: msg("Plasturgie"),
  pharma: msg("Pharmaceutique"),
  food: msg("Agroalimentaire"),
  brewing: msg("Brasserie et boissons"),
  chemical: msg("Chimie"),
  other: msg("Autre"),
};

/** Regroupe les variables par unité : une courbe par unité, jamais deux échelles sur un axe. */
export function groupByUnit(states: Variable[]): Variable[][] {
  const groups = new Map<string, Variable[]>();
  for (const v of states)
    groups.set(v.unit, [...(groups.get(v.unit) ?? []), v]);
  return [...groups.values()];
}

/** Écart signé avec flèche : la couleur n'est jamais seule à porter le sens (docs/05 §4.5). */
export function delta(a: number, b: number, fmt: (x: number) => string): string {
  if (a === b) return tr("= identique");
  const arrow = b > a ? "▲" : "▼";
  const sign = b > a ? "+" : "−";
  const abs = fmt(Math.abs(b - a));
  return a === 0
    ? `${sign}${abs} ${arrow}`
    : `${sign}${abs} (${sign}${fmt(Math.abs(((b - a) / a) * 100))} %) ${arrow}`;
}

/** Abscisses d'un résultat : positions (modèle stationnaire) ou instants (modèle dynamique). */
export const axisValues = (r: NonNullable<RunDetail["result"]>) =>
  r.position_m ?? r.time_s ?? [];
