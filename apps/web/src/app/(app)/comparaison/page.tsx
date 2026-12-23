"use client";

import { useSearchParams } from "next/navigation";
import { RunChart } from "@/components/RunChart";
import { Breadcrumb, ErrorAlert, Loading, Panel } from "@/components/ui";
import { axisValues, delta, groupByUnit, useResource } from "@/lib/client";
import type { RunDetail, Variable } from "@/lib/types";
import { useT } from "@/lib/i18n/client";

type Row = { v: Variable; kind: string; a: number; b: number };

export default function ComparisonPage() {
  const params = useSearchParams();
  const a = useResource<RunDetail>(`/runs/${params.get("a")}`);
  const b = useResource<RunDetail>(`/runs/${params.get("b")}`);
  const { t, fmt } = useT();
  const error = a.error ?? b.error;
  if (error) return <ErrorAlert error={error} />;
  if (!a.data || !b.data) return <Loading />;
  const [ra, rb] = [a.data, b.data];
  if (ra.model_id !== rb.model_id || !ra.result || !rb.result || !ra.model)
    return (
      <ErrorAlert
        error={{
          message: t(
            "Ces deux runs ne sont pas comparables : ils doivent avoir réussi et utiliser le même modèle.",
          ),
        }}
      />
    );
  const model = ra.model;
  const spatial = model.axis === "position";
  const inputs: Row[] = [
    ...model.parameters.map((v) => ({
      v,
      kind: "Paramètre",
      a: ra.inputs.parameters[v.name],
      b: rb.inputs.parameters[v.name],
    })),
    ...(spatial ? [] : model.states).map((v) => ({
      v,
      kind: "Condition initiale",
      a: ra.inputs.initial_state[v.name],
      b: rb.inputs.initial_state[v.name],
    })),
  ];
  const changed = inputs.filter((r) => r.a !== r.b);
  const last = (r: RunDetail, k: string) =>
    r.result!.series[k][r.result!.series[k].length - 1];
  const nameA = `A · ${ra.scenario_name}`;
  const nameB = `B · ${rb.scenario_name}`;
  return (
    <div className="flex max-w-6xl flex-col gap-6">
      <div>
        <Breadcrumb
          items={[
            { label: t("Projets"), href: "/projets" },
            { label: ra.study_name, href: `/etudes/${ra.study_id}` },
            { label: t("Comparaison") },
          ]}
        />
        <h1 className="text-2xl font-semibold">
          {t("Comparaison : « {a} » et « {b} »", { a: ra.scenario_name, b: rb.scenario_name })}
        </h1>
        <p className="text-text-muted">{model.title}</p>
      </div>
      {[ra, rb].some((r) => r.warnings.length > 0) && (
        <div role="note" className="rounded-md border border-warning p-3">
          <p className="font-semibold text-warning">
            <span aria-hidden="true">⚠ </span>
            {t("Avertissements de domaine")}
          </p>
          <ul className="list-disc pl-5">
            {[ra, rb].flatMap((r, i) =>
              r.warnings.map((w) => (
                <li
                  key={`${i}${w.message}`}
                >{`${i ? "B" : "A"} : ${w.message}`}</li>
              )),
            )}
          </ul>
        </div>
      )}
      <Panel title={t("Ce qui change entre A et B")}>
        {changed.length === 0 ? (
          <p>{t("Les deux runs utilisent exactement les mêmes entrées.")}</p>
        ) : (
          <DiffTable
            caption={t("Entrées qui diffèrent")}
            rows={changed}
            nameA={nameA}
            nameB={nameB}
          />
        )}
        <p className="mt-2 text-text-muted">
          {t("{n} autre(s) entrée(s) identique(s).", { n: inputs.length - changed.length })}
          {!spatial &&
            t(" Horizon : {a} h et {b} h ; méthode : {ma} et {mb}.", {
              a: fmt((ra.inputs.settings.horizon_s ?? 0) / 3600),
              b: fmt((rb.inputs.settings.horizon_s ?? 0) / 3600),
              ma: ra.inputs.settings.method ?? "",
              mb: rb.inputs.settings.method ?? "",
            })}
        </p>
      </Panel>
      <Panel title={t("Effet sur les résultats")}>
        <DiffTable
          caption={
            spatial ? t("Grandeurs calculées") : t("Valeur en fin de simulation")
          }
          rows={
            spatial
              ? model.outputs.map((v) => ({
                  v,
                  kind: "Grandeur calculée",
                  a: ra.result!.outputs![v.name] ?? NaN,
                  b: rb.result!.outputs![v.name] ?? NaN,
                }))
              : model.states.map((v) => ({
                  v,
                  kind: "Valeur finale",
                  a: last(ra, v.name),
                  b: last(rb, v.name),
                }))
          }
          nameA={nameA}
          nameB={nameB}
        />
        <div className="mt-6 flex flex-col gap-8">
          {groupByUnit(model.states).map((vars) => (
            <RunChart
              key={vars[0].unit}
              spatial={spatial}
              title={vars.map((v) => v.description).join(", ")}
              unit={vars[0].unit}
              lines={vars.flatMap((v) =>
                [ra, rb].map((r, i) => ({
                  key: `${v.name}-${i}`,
                  label: `${v.name} — ${i ? nameB : nameA}`,
                  x: axisValues(r.result!),
                  y: r.result!.series[v.name],
                })),
              )}
            />
          ))}
        </div>
      </Panel>
    </div>
  );
}

function DiffTable({
  caption,
  rows,
  nameA,
  nameB,
}: {
  caption: string;
  rows: Row[];
  nameA: string;
  nameB: string;
}) {
  const { t, fmt } = useT();
  return (
    <div className="overflow-x-auto">
      <table className="tabular w-full text-sm">
        <caption className="mb-2 text-left font-medium">{caption}</caption>
        <thead>
          <tr className="text-left">
            <th scope="col" className="px-2">
              {t("Grandeur")}
            </th>
            <th scope="col" className="px-2 text-right">
              {nameA}
            </th>
            <th scope="col" className="px-2 text-right">
              {nameB}
            </th>
            <th scope="col" className="px-2 text-right">
              {t("Écart (B − A)")}
            </th>
            <th scope="col" className="px-2">
              {t("Unité")}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ v, kind, a, b }) => (
            <tr
              key={`${kind}-${v.name}`}
              className="border-t border-border-subtle"
            >
              <th scope="row" className="px-2 text-left font-normal">
                {v.description}{" "}
                <span className="font-mono text-xs">({v.name})</span>
              </th>
              <td className="px-2 text-right">{fmt(a)}</td>
              <td className="px-2 text-right">{fmt(b)}</td>
              <td className="px-2 text-right">{delta(a, b, fmt)}</td>
              <td className="px-2 font-mono text-xs">{v.unit}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
