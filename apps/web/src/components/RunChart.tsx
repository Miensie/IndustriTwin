"use client";

import * as echarts from "echarts";
import { useEffect, useId, useRef, useState } from "react";
import { fmt } from "@/lib/client";
import type { Variable } from "@/lib/types";

type Result = {
  time_s: number[];
  series: Record<string, number[]>;
  units: Record<string, string>;
};

const TABLE_ROWS = 50;

/** Courbes d'un groupe de variables de même unité, avec tableau de données équivalent. */
export function RunChart({
  result,
  variables,
  title,
}: {
  result: Result;
  variables: Variable[];
  title: string;
}) {
  const id = useId();
  const container = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState<string[]>(variables.map((v) => v.name));
  const unit = variables[0].unit;
  const hours = result.time_s[result.time_s.length - 1] >= 7200;
  const tUnit = hours ? "h" : "s";
  const t = result.time_s.map((x) => (hours ? x / 3600 : x));

  useEffect(() => {
    const el = container.current;
    if (!el) return;
    const css = getComputedStyle(document.documentElement);
    const color = (name: string) => css.getPropertyValue(name).trim();
    const chart = echarts.init(el, undefined, { renderer: "svg" });
    chart.setOption({
      // Description en français ; les valeurs détaillées sont dans le tableau relié par aria-describedby.
      aria: {
        enabled: true,
        label: {
          description: `Graphique : ${title}, en ${unit}, en fonction du temps en ${tUnit}.`,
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
        name: `t [${tUnit}]`,
        nameLocation: "middle",
        nameGap: 30,
        min: 0,
        max: t[t.length - 1],
      },
      yAxis: { type: "value", name: `[${unit}]`, scale: true },
      dataZoom: [{ type: "inside" }],
      series: variables
        .filter((v) => shown.includes(v.name))
        .map((v) => ({
          name: `${v.description} (${v.name})`,
          type: "line",
          showSymbol: false,
          data: t.map((x, i) => [x, result.series[v.name][i]]),
        })),
    });
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(el);
    return () => {
      resize.disconnect();
      chart.dispose();
    };
  }, [result, variables, shown, t, tUnit, unit, title]);

  const step = Math.max(1, Math.ceil(t.length / TABLE_ROWS));
  const rows = t
    .map((x, i) => i)
    .filter((i) => i % step === 0 || i === t.length - 1);
  return (
    <figure className="flex flex-col gap-3">
      <figcaption className="font-semibold">{title}</figcaption>
      {variables.length > 1 && (
        <fieldset className="flex flex-wrap gap-4">
          <legend className="sr-only">Variables affichées</legend>
          {variables.map((v) => (
            <label key={v.name} className="flex min-h-6 items-center gap-2">
              <input
                type="checkbox"
                checked={shown.includes(v.name)}
                onChange={(e) =>
                  setShown(
                    e.target.checked
                      ? [...shown, v.name]
                      : shown.filter((n) => n !== v.name),
                  )
                }
              />
              {v.description} ({v.name})
            </label>
          ))}
        </fieldset>
      )}
      <div
        ref={container}
        role="img"
        aria-label={`Graphique : ${title}`}
        aria-describedby={`${id}-table`}
        className="h-80 w-full"
      />
      <details>
        <summary className="cursor-pointer">
          Tableau des valeurs ({rows.length} points sur {t.length})
        </summary>
        <div className="mt-2 max-h-96 overflow-auto">
          <table
            id={`${id}-table`}
            className="tabular w-full text-right text-sm"
          >
            <caption className="sr-only">
              {title} : valeurs échantillonnées
            </caption>
            <thead>
              <tr>
                <th scope="col" className="px-2">
                  t [{tUnit}]
                </th>
                {variables.map((v) => (
                  <th key={v.name} scope="col" className="px-2">
                    {v.name} [{v.unit}]
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((i) => (
                <tr key={i} className="border-t border-border-subtle">
                  <td className="px-2">{fmt(t[i])}</td>
                  {variables.map((v) => (
                    <td key={v.name} className="px-2">
                      {fmt(result.series[v.name][i])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
