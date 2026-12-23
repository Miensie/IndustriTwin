"use client";

import * as echarts from "echarts";
import { useEffect, useId, useRef, useState } from "react";
import { useT } from "@/lib/i18n/client";

/** Une courbe ; chaque courbe a sa propre grille (runs d'horizons différents). */
export type Line = { key: string; label: string; x: number[]; y: number[] };

const TABLE_ROWS = 50;

const sample = (n: number) => {
  const step = Math.max(1, Math.ceil(n / TABLE_ROWS));
  return [...Array(n).keys()].filter((i) => i % step === 0 || i === n - 1);
};

/** Courbes de même unité, avec cases à cocher et tableau de données équivalent. */
export function RunChart({
  title,
  unit,
  lines,
  spatial = false,
}: {
  title: string;
  unit: string;
  lines: Line[];
  spatial?: boolean;
}) {
  const id = useId();
  const container = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState<string[]>(lines.map((l) => l.key));
  const { t, fmt } = useT();
  const hours =
    !spatial && Math.max(...lines.map((l) => l.x[l.x.length - 1])) >= 7200;
  // Axe : temps (modèle dynamique) ou position le long de l'équipement (modèle stationnaire).
  const axisName = spatial ? "x" : "t";
  const tUnit = spatial ? "m" : hours ? "h" : "s";
  const tx = (x: number) => (hours ? x / 3600 : x);

  useEffect(() => {
    const el = container.current;
    if (!el) return;
    const css = getComputedStyle(document.documentElement);
    const color = (name: string) => css.getPropertyValue(name).trim();
    const chart = echarts.init(el, undefined, { renderer: "svg" });
    chart.setOption({
      // Description dans la langue de la page ; les valeurs détaillées sont dans le tableau relié.
      aria: {
        enabled: true,
        label: {
          description: spatial
            ? t("Graphique : {title}, en {unit}, en fonction de la position en {x}.", {
                title,
                unit,
                x: tUnit,
              })
            : t("Graphique : {title}, en {unit}, en fonction du temps en {x}.", {
                title,
                unit,
                x: tUnit,
              }),
        },
      },
      animation: false,
      color: [
        color("--accent"),
        color("--primary"),
        color("--warning"),
        color("--success"),
      ],
      textStyle: { color: color("--text"), fontFamily: "inherit" },
      grid: { left: 70, right: 20, top: 30, bottom: 50 },
      tooltip: {
        trigger: "axis",
        valueFormatter: (x: number) => `${fmt(x)} ${unit}`,
      },
      legend: { show: false },
      toolbox: { feature: { saveAsImage: { title: "PNG", name: title } } },
      xAxis: {
        type: "value",
        name: `${axisName} [${tUnit}]`,
        nameLocation: "middle",
        nameGap: 30,
        min: 0,
      },
      yAxis: { type: "value", name: `[${unit}]`, scale: true },
      dataZoom: [{ type: "inside" }],
      series: lines
        .filter((l) => shown.includes(l.key))
        .map((l, i) => ({
          name: l.label,
          type: "line",
          showSymbol: false,
          // Pointillés en plus de la couleur : les courbes se distinguent sans la couleur.
          lineStyle: { type: i % 2 ? "dashed" : "solid" },
          data: l.x.map((x, j) => [tx(x), l.y[j]]),
        })),
    });
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(el);
    return () => {
      resize.disconnect();
      chart.dispose();
    };
  });

  // Un seul axe de temps dans le tableau quand toutes les courbes partagent la même grille.
  const shared = lines.every((l) => l.x === lines[0].x);
  const n = Math.max(...lines.map((l) => l.x.length));
  const rows = sample(n);
  return (
    <figure className="flex flex-col gap-3">
      <figcaption className="font-semibold">{title}</figcaption>
      {lines.length > 1 && (
        <fieldset className="flex flex-wrap gap-4">
          <legend className="sr-only">{t("Courbes affichées")}</legend>
          {lines.map((l) => (
            <label key={l.key} className="flex min-h-6 items-center gap-2">
              <input
                type="checkbox"
                checked={shown.includes(l.key)}
                onChange={(e) =>
                  setShown(
                    e.target.checked
                      ? [...shown, l.key]
                      : shown.filter((k) => k !== l.key),
                  )
                }
              />
              {l.label}
            </label>
          ))}
        </fieldset>
      )}
      <div
        ref={container}
        role="img"
        aria-label={t("Graphique : {title}", { title })}
        aria-describedby={`${id}-table`}
        className="h-80 w-full"
      />
      <details>
        <summary className="cursor-pointer">
          {t("Tableau des valeurs (échantillon de {n} points)", { n: rows.length })}
        </summary>
        <div className="mt-2 max-h-96 overflow-auto">
          <table
            id={`${id}-table`}
            className="tabular w-full text-right text-sm"
          >
            <caption className="sr-only">
              {t("{title} : valeurs échantillonnées", { title })}
            </caption>
            <thead>
              <tr>
                {shared && (
                  <th scope="col" className="px-2">
                    {axisName} [{tUnit}]
                  </th>
                )}
                {lines.map((l) => [
                  !shared && (
                    <th key={`${l.key}-t`} scope="col" className="px-2">
                      {axisName} [{tUnit}] ({l.label})
                    </th>
                  ),
                  <th key={l.key} scope="col" className="px-2">
                    {l.label} [{unit}]
                  </th>,
                ])}
              </tr>
            </thead>
            <tbody>
              {rows.map((i) => (
                <tr key={i} className="border-t border-border-subtle">
                  {shared && <td className="px-2">{fmt(tx(lines[0].x[i]))}</td>}
                  {lines.map((l) => {
                    // Même position relative dans chaque série quand les grilles diffèrent.
                    const j =
                      n === 1
                        ? 0
                        : Math.round((i * (l.x.length - 1)) / (n - 1));
                    return [
                      !shared && (
                        <td key={`${l.key}-t`} className="px-2">
                          {fmt(tx(l.x[j]))}
                        </td>
                      ),
                      <td key={l.key} className="px-2">
                        {fmt(l.y[j])}
                      </td>,
                    ];
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
