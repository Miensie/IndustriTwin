"use client";

import dynamic from "next/dynamic";
import { useParams } from "next/navigation";
import { Fragment, useEffect, useId, useState } from "react";
import { ModelSheet } from "@/components/ModelSheet";
import { RunChart } from "@/components/RunChart";
import { Tabs } from "@/components/Tabs";
import {
  Breadcrumb,
  ErrorAlert,
  Loading,
  Panel,
  RunStatusBadge,
} from "@/components/ui";
import {
  axisValues,
  groupByUnit,
  useResource,
} from "@/lib/client";
import type { LibraryRun, RunDetail, StudyRun } from "@/lib/types";
import { isLibraryRun } from "@/lib/types";
import { useT } from "@/lib/i18n/client";
import { msg } from "@/lib/i18n/core";

// three.js n'est chargé que sur les pages qui affichent une vue 3D.
const Exchanger3D = dynamic(() => import("@/components/Exchanger3D"), {
  ssr: false,
  loading: () => <Loading label={msg("Chargement de la vue 3D…")} />,
});
const FieldView = dynamic(() => import("@/components/FieldView"), {
  ssr: false,
  loading: () => <Loading label={msg("Chargement du champ…")} />,
});

export default function RunPage() {
  const { t } = useT();
  const { id } = useParams<{ id: string }>();
  const { data: run, error, reload } = useResource<RunDetail>(`/runs/${id}`);
  const pending = run?.status === "queued" || run?.status === "running";
  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(() => void reload(), 1000);
    return () => clearInterval(timer);
  }, [pending, reload]);
  if (error) return <ErrorAlert error={error} />;
  if (!run) return <Loading />;
  if (!isLibraryRun(run)) return <AdvancedRun run={run} />;
  return (
    <div className="flex max-w-6xl flex-col gap-6">
      <RunHeader run={run} />
      <StatusBanner run={run} />
      <ConfidenceNote confidence={run.confidence} />
      {run.warnings.length > 0 && (
        <div role="note" className="rounded-md border border-warning p-3">
          <p className="font-semibold text-warning">
            <span aria-hidden="true">⚠ </span>
            {t("Avertissements de domaine")}
          </p>
          <ul className="list-disc pl-5">
            {run.warnings.map((w) => (
              <li key={w.message}>{w.message}</li>
            ))}
          </ul>
        </div>
      )}
      {run.result && (
        <Panel
          title={t("Résultats")}
          actions={
            <p className="flex gap-3 text-sm">
              <a
                className="text-primary underline"
                href={`/api/runs/${run.id}/export.csv`}
              >
                {t("CSV (virgule)")}
              </a>
              <a
                className="text-primary underline"
                href={`/api/runs/${run.id}/report.pdf`}
              >
                {t("Rapport PDF")}
              </a>
              <a
                className="text-primary underline"
                href={`/api/runs/${run.id}/export.csv?sep=semicolon`}
              >
                {t("CSV (point-virgule, Excel)")}
              </a>
            </p>
          }
        >
          <div className="flex flex-col gap-8">
            {run.result.outputs && <Outputs run={run} />}
            {groupByUnit(run.model.states).map((vars) => (
              <RunChart
                key={vars[0].unit}
                spatial={run.model.axis === "position"}
                title={vars.map((v) => v.description).join(", ")}
                unit={vars[0].unit}
                lines={vars.map((v) => ({
                  key: v.name,
                  label: `${v.description} (${v.name})`,
                  x: axisValues(run.result!),
                  y: run.result!.series[v.name],
                }))}
              />
            ))}
          </div>
        </Panel>
      )}
      {run.result?.position_m && run.model_id === "counterflow-exchanger" && (
        <Panel title={t("Vue 3D de l'échangeur")}>
          <Exchanger3D
            x={run.result.position_m}
            hot={run.result.series.T_h}
            cold={run.result.series.T_c}
          />
        </Panel>
      )}
      {run.status === "succeeded" && <CompareWith run={run} />}
      <Panel title={t("Traçabilité")}>
        <Tabs
          label={t("Détails du run")}
          tabs={[
            { title: t("Paramètres"), content: <Inputs run={run} /> },
            {
              title: t("Équations, hypothèses et limites"),
              content: <ModelSheet model={run.model} />,
            },
            { title: t("Journal du solveur"), content: <SolverLog run={run} /> },
          ]}
        />
      </Panel>
    </div>
  );
}

function RunHeader({ run }: { run: LibraryRun }) {
  const { t, fmtDate } = useT();
  return (
    <div>
      <Breadcrumb
        items={[
          { label: t("Projets"), href: "/projets" },
          { label: run.study_name, href: `/etudes/${run.study_id}` },
          { label: t("Scénario « {name} »", { name: run.scenario_name }) },
        ]}
      />
      <h1 className="text-2xl font-semibold">
        {t("Résultats du scénario « {name} »", { name: run.scenario_name })}
      </h1>
      <p className="text-text-muted">
        {run.model.title} · {t("run du {date}", { date: fmtDate(run.queued_at) })}
      </p>
    </div>
  );
}

/** Statut calculé par le serveur à partir des sources des valeurs : jamais déclaré à la main. */
function ConfidenceNote({
  confidence,
}: {
  confidence: RunDetail["confidence"];
}) {
  const { t } = useT();
  const exploratory = confidence.level === "exploratory";
  return (
    <div
      role="note"
      className={`rounded-md border p-3 ${exploratory ? "border-warning" : "border-border-subtle"}`}
    >
      <p className={`font-semibold ${exploratory ? "text-warning" : ""}`}>
        {exploratory && <span aria-hidden="true">⚠ </span>}
        {t("Statut de confiance : {label}", { label: confidence.label })}
      </p>
      {confidence.reasons.length > 0 && (
        <details>
          <summary className="cursor-pointer">
            {t("Pourquoi ({n})", { n: confidence.reasons.length })}
          </summary>
          <ul className="list-disc pl-5">
            {confidence.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function StatusBanner({ run }: { run: LibraryRun }) {
  const { t, fmt } = useT();
  const r = run.solver_report;
  const failed = run.status === "failed" || run.status === "timeout";
  return (
    <div
      role={failed ? "alert" : "status"}
      className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-md border border-border-subtle bg-surface p-3"
    >
      <RunStatusBadge status={run.status} />
      {r && run.model.axis === "position" && (
        <span className="text-text-muted">
          {t("régime stationnaire · solution analytique")}
        </span>
      )}
      {r && run.model.axis === "time" && (
        <span className="tabular text-text-muted">
          {t("méthode {m} · {steps} pas · {n} évaluations", {
            m: r.method,
            steps: r.steps,
            n: r.rhs_evaluations,
          })}
          {run.cpu_seconds !== null && ` · ${fmt(run.cpu_seconds)} s CPU`}
        </span>
      )}
      {run.error && <span className="text-danger">{run.error}</span>}
      {(run.status === "queued" || run.status === "running") && (
        <span className="text-text-muted">{t("Mise à jour automatique…")}</span>
      )}
    </div>
  );
}

function Inputs({ run }: { run: LibraryRun }) {
  const { t, fmt } = useT();
  const rows = [
    ...run.model.parameters.map((v) => ({
      v,
      x: run.inputs.parameters[v.name],
      kind: msg("Paramètre"),
    })),
    ...(run.model.axis === "position" ? [] : run.model.states).map((v) => ({
      v,
      x: run.inputs.initial_state[v.name],
      kind: msg("Condition initiale"),
    })),
  ];
  const s = run.inputs.settings;
  return (
    <div className="flex flex-col gap-3 overflow-x-auto">
      <table className="tabular w-full text-sm">
        <caption className="sr-only">{t("Valeurs utilisées pour ce run")}</caption>
        <thead>
          <tr className="text-left">
            <th scope="col" className="px-2">
              {t("Grandeur")}
            </th>
            <th scope="col" className="px-2">
              {t("Type")}
            </th>
            <th scope="col" className="px-2 text-right">
              {t("Valeur")}
            </th>
            <th scope="col" className="px-2">
              {t("Unité")}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ v, x, kind }) => (
            <tr
              key={`${kind}-${v.name}`}
              className="border-t border-border-subtle"
            >
              <th scope="row" className="px-2 text-left font-normal">
                {v.description}{" "}
                <span className="font-mono text-xs">({v.name})</span>
              </th>
              <td className="px-2">{t(kind)}</td>
              <td className="px-2 text-right">{fmt(x)}</td>
              <td className="px-2 font-mono text-xs">{v.unit}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        {run.model.axis === "position"
          ? t("Régime stationnaire · profil calculé en {n} points", { n: s.n_points })
          : t(
              "Horizon {h} h · méthode {m} · tolérances relative {rtol} et absolue {atol} · {n} points",
              {
                h: fmt((s.horizon_s ?? 0) / 3600),
                m: s.method ?? "",
                rtol: s.rtol,
                atol: s.atol,
                n: s.n_points,
              },
            )}
      </p>
    </div>
  );
}

function SolverLog({ run }: { run: LibraryRun }) {
  const { t, fmtDate } = useT();
  const r = run.solver_report;
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
      <dt>{t("Modèle")}</dt>
      <dd className="font-mono">
        {run.model_id} {run.model_version}
      </dd>
      <dt>sim-core</dt>
      <dd className="font-mono">{run.sim_core_version ?? "—"}</dd>
      <dt>{t("Empreinte")}</dt>
      <dd className="font-mono break-all">{run.fingerprint ?? "—"}</dd>
      {r && (
        <>
          <dt>{t("Message du solveur")}</dt>
          <dd lang="en" className="font-mono">
            {r.message}
          </dd>
          <dt>{t("Évaluations du jacobien")}</dt>
          <dd className="tabular">{r.jacobian_evaluations}</dd>
          {r.isolation && (
            <>
              <dt>{t("Isolement du calcul")}</dt>
              <dd>
                {r.isolation === "network_off"
                  ? t("Réseau coupé")
                  : t("Non isolé du réseau")}
              </dd>
            </>
          )}
        </>
      )}
      <dt>{t("Mis en file")}</dt>
      <dd>{fmtDate(run.queued_at)}</dd>
      {run.finished_at && (
        <>
          <dt>{t("Terminé")}</dt>
          <dd>{fmtDate(run.finished_at)}</dd>
        </>
      )}
    </dl>
  );
}

function CompareWith({ run }: { run: LibraryRun }) {
  const { t, fmtDate } = useT();
  const { data } = useResource<StudyRun[]>(`/studies/${run.study_id}/runs`);
  const others =
    data?.filter((r) => r.status === "succeeded" && r.id !== run.id) ?? [];
  return (
    <Panel title={t("Comparer avec un autre run")}>
      {others.length === 0 ? (
        <p>
          {t("Aucun autre run réussi sur cette étude. Créez un second scénario dans le studio pour comparer.")}
        </p>
      ) : (
        // Formulaire GET natif : la comparaison s'ouvre même sans JavaScript.
        <form action="/comparaison" className="flex flex-wrap items-end gap-3">
          <input type="hidden" name="a" value={run.id} />
          <label className="flex flex-col gap-1">
            <span className="text-sm font-medium">{t("Run à comparer (B)")}</span>
            <select
              name="b"
              className="min-h-9 rounded-md border border-border-input bg-surface px-3"
            >
              {others.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.scenario_name} · {fmtDate(r.queued_at)}
                </option>
              ))}
            </select>
          </label>
          <button
            type="submit"
            className="min-h-9 rounded-md bg-primary-bg px-4 font-medium text-on-primary"
          >
            {t("Comparer")}
          </button>
        </form>
      )}
    </Panel>
  );
}

function Outputs({ run }: { run: LibraryRun }) {
  const { t, fmt } = useT();
  return (
    <div className="overflow-x-auto">
      <table className="tabular w-full text-sm">
        <caption className="mb-2 text-left font-medium">
          {t("Grandeurs calculées")}
        </caption>
        <tbody>
          {run.model.outputs.map((v) => (
            <tr key={v.name} className="border-t border-border-subtle">
              <th scope="row" className="px-2 text-left font-normal">
                {v.description}{" "}
                <span className="font-mono text-xs">({v.name})</span>
              </th>
              <td className="px-2 text-right font-semibold">
                {fmt(run.result!.outputs![v.name] ?? NaN)}
              </td>
              <td className="px-2 font-mono text-xs">{v.unit}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// Grandeurs rendues par les moteurs avancés (SI) ; les autres s'affichent sans unité.
const OUTPUT_UNITS: Record<string, string> = {
  T_min: "K",
  T_max: "K",
  t_threshold: "s",
  displacement_max: "m",
  von_mises_max: "Pa",
};

/** Séries d'une étude avancée : un graphique par unité (concentrations, températures…). */
function AdvancedSeries({ result }: { result: NonNullable<RunDetail["result"]> }) {
  const { t } = useT();
  const time = result.time_s ?? [];
  const byUnit = new Map<string, string[]>();
  for (const name of Object.keys(result.series).sort())
    byUnit.set(result.units[name], [...(byUnit.get(result.units[name]) ?? []), name]);
  return (
    <>
      {[...byUnit].map(([unit, names]) => (
        <Panel key={unit} title={t("Évolution ({unit})", { unit })}>
          <RunChart
            title={t("Évolution des grandeurs en {unit}", { unit })}
            unit={unit}
            lines={names.map((n) => ({ key: n, label: n, x: time, y: result.series[n] }))}
          />
        </Panel>
      ))}
    </>
  );
}

/** Profil d'un champ 1D à l'instant choisi au curseur. */
function Profile({ result }: { result: NonNullable<RunDetail["result"]> }) {
  const { t, fmt } = useT();
  const id = useId();
  const time = result.time_s ?? [];
  const field = result.field_tx ?? [];
  const [i, setI] = useState(time.length - 1);
  const unit = Object.values(result.units)[0] ?? "";
  return (
    <Panel title={t("Profil dans l'épaisseur")}>
      <div className="mb-3 flex max-w-md flex-col gap-1">
        <label htmlFor={`${id}-t`} className="text-sm font-medium">
          {t("Instant affiché : t = {t} s", { t: fmt(time[i]) })}
        </label>
        <input
          id={`${id}-t`}
          type="range"
          min={0}
          max={time.length - 1}
          value={i}
          onChange={(e) => setI(Number(e.target.value))}
        />
      </div>
      <RunChart
        key={i}
        title={t("Profil à t = {t} s", { t: fmt(time[i]) })}
        unit={unit}
        spatial
        lines={[{ key: "profil", label: `t = ${fmt(time[i])} s`, x: result.position_m ?? [], y: field[i] }]}
      />
    </Panel>
  );
}

function AdvancedRun({ run }: { run: RunDetail }) {
  const { t, fmt, fmtDate } = useT();
  const failed = run.status === "failed" || run.status === "timeout";
  const outputs = Object.entries(run.result?.outputs ?? {});
  return (
    <div className="flex max-w-6xl flex-col gap-6">
      <div>
        <Breadcrumb
          items={[
            { label: t("Projets"), href: "/projets" },
            { label: run.study_name, href: `/etudes/${run.study_id}` },
            { label: run.scenario_name },
          ]}
        />
        <h1 className="text-2xl font-semibold">
          {run.study_name} · {run.scenario_name}
        </h1>
        <p className="text-text-muted">
          {t("Étude avancée ({kind})", { kind: run.model_id.replace("spec:", "") })} ·{" "}
          {t("run du {date}", { date: fmtDate(run.queued_at) })}
        </p>
      </div>
      <div
        role={failed ? "alert" : "status"}
        className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-md border border-border-subtle bg-surface p-3"
      >
        <RunStatusBadge status={run.status} />
        {run.error && <span className="text-danger">{run.error}</span>}
        {(run.status === "queued" || run.status === "running") && (
          <span className="text-text-muted">{t("Mise à jour automatique…")}</span>
        )}
      </div>
      <ConfidenceNote confidence={run.confidence} />
      {outputs.length > 0 && (
        <Panel title={t("Grandeurs calculées (unités SI)")}>
          <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
            {outputs.map(([name, value]) => (
              <Fragment key={name}>
                <dt className="font-mono">{name}</dt>
                <dd className="tabular">
                  {value === null
                    ? t("jamais atteint")
                    : `${fmt(value)} ${OUTPUT_UNITS[name] ?? ""}`}
                </dd>
              </Fragment>
            ))}
          </dl>
        </Panel>
      )}
      {run.result?.field && (
        <Panel title={t("Champ")}>
          <FieldView field={run.result.field} at={run.result.time_s?.at(-1)} />
        </Panel>
      )}
      {run.result?.field_tx && run.result.position_m && <Profile result={run.result} />}
      {run.result && run.result.time_s && Object.keys(run.result.series).length > 0 && (
        <AdvancedSeries result={run.result} />
      )}
      {run.result && Object.keys(run.result.series).length > 0 && (
        <a className="underline" href={`/api/runs/${run.id}/export.csv`}>
          {t("Télécharger les séries (CSV)")}
        </a>
      )}
    </div>
  );
}
