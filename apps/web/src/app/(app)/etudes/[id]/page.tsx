"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { ModelSheet } from "@/components/ModelSheet";
import { SpecEditor } from "@/components/SpecEditor";
import {
  QuantityFields,
  draftIsValid,
  parseDraft,
  toDraft,
  type Draft,
} from "@/components/QuantityFields";
import {
  Breadcrumb,
  Button,
  ErrorAlert,
  Field,
  Loading,
  Panel,
  RunStatusBadge,
  inputClass,
  useSubmit,
} from "@/components/ui";
import { api, useResource } from "@/lib/client";
import type {
  Project,
  RunSummary,
  Scenario,
  LibraryStudy,
  StudyDetail,
  Version,
} from "@/lib/types";
import { isLibraryStudy } from "@/lib/types";
import { useT } from "@/lib/i18n/client";

const METHODS = ["RK45", "DOP853", "BDF", "Radau", "LSODA"];

export default function StudioPage() {
  const { id } = useParams<{ id: string }>();
  const study = useResource<StudyDetail>(`/studies/${id}`);
  const { t, fmtDate } = useT();
  const scenarios = useResource<Scenario[]>(`/studies/${id}/scenarios`);
  const { data: project } = useResource<Project>(
    study.data ? `/projects/${study.data.project_id}` : null,
  );
  if (study.error) return <ErrorAlert error={study.error} />;
  if (!study.data || !scenarios.data) return <Loading />;
  const st = study.data;
  const latest = st.latest_version;
  if (!isLibraryStudy(st))
    // key : l'éditeur repart de la version enregistrée.
    return <AdvancedStudy key={st.latest_version.id} study={st} onSaved={study.reload} />;
  return (
    <div className="flex flex-col gap-6">
      <div>
        <Breadcrumb
          items={[
            { label: t("Projets"), href: "/projets" },
            {
              label: project?.name ?? t("Projet"),
              href: `/projets/${st.project_id}`,
            },
            { label: `${st.name} · version ${latest.number}` },
          ]}
        />
        <h1 className="text-2xl font-semibold">{st.name}</h1>
        <p className="text-text-muted">
          {st.model.title} ·{" "}
          {t("version {n} du {date}", { n: latest.number, date: fmtDate(latest.created_at) })}
          {latest.comment && ` · « ${latest.comment} »`}
        </p>
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="flex flex-col gap-6">
          {/* key : le formulaire repart des valeurs de la nouvelle version après enregistrement. */}
          <VersionForm key={latest.id} study={st} onSaved={study.reload} />
          <ScenarioForm
            key={`s-${latest.id}`}
            study={st}
            version={latest}
            onCreated={scenarios.reload}
          />
          <Panel title={t("Scénarios et runs")}>
            {scenarios.data.length === 0 ? (
              <p>{t("Aucun scénario. Créez-en un ci-dessus pour lancer une simulation.")}</p>
            ) : (
              <ul className="flex flex-col gap-4">
                {scenarios.data.map((s) => (
                  <ScenarioItem key={s.id} scenario={s} versions={st.versions} />
                ))}
              </ul>
            )}
          </Panel>
        </div>
        <aside aria-label={t("Fiche du modèle")} className="flex flex-col gap-6">
          <Panel title={t("Fiche du modèle")}>
            <ModelSheet model={st.model} />
          </Panel>
        </aside>
      </div>
    </div>
  );
}

function VersionForm({
  study,
  onSaved,
}: {
  study: LibraryStudy;
  onSaved: () => Promise<void>;
}) {
  const v = study.latest_version;
  const [params, setParams] = useState<Draft>(toDraft(v.parameters));
  const [state, setState] = useState<Draft>(toDraft(v.initial_state));
  const [comment, setComment] = useState("");
  const { pending, error, run } = useSubmit();
  const { t } = useT();
  // Un modèle stationnaire n'a pas de conditions initiales.
  const timeBased = study.model.axis === "time";
  const valid =
    draftIsValid(study.model.parameters, params) &&
    (!timeBased || draftIsValid(study.model.states, state));
  return (
    <Panel title={t("Paramètres (version {n})", { n: v.number })}>
      <form
        className="flex flex-col gap-5"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            await api<Version>(`/studies/${study.id}/versions`, {
              method: "POST",
              body: {
                parameters: parseDraft(params),
                initial_state: timeBased ? parseDraft(state) : {},
                comment,
              },
            });
            await onSaved();
          });
        }}
      >
        <ErrorAlert error={error} />
        <QuantityFields
          variables={study.model.parameters}
          draft={params}
          onChange={setParams}
          sources={v.sources}
        />
        {timeBased && (
          <fieldset className="flex flex-col gap-3">
            <legend className="mb-2 font-semibold">{t("Conditions initiales")}</legend>
            <QuantityFields
              variables={study.model.states}
              draft={state}
              onChange={setState}
              sources={v.sources}
            />
          </fieldset>
        )}
        <Field
          label={t("Commentaire de version (facultatif)")}
          hint={t("Ce qui change et pourquoi : il apparaîtra dans l'historique.")}
        >
          {(p) => (
            <input
              {...p}
              maxLength={500}
              className={inputClass}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
            />
          )}
        </Field>
        <div>
          <Button type="submit" disabled={pending || !valid}>
            {t("Enregistrer la version {n}", { n: v.number + 1 })}
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function ScenarioForm({
  study,
  version,
  onCreated,
}: {
  study: LibraryStudy;
  version: Version;
  onCreated: () => Promise<void>;
}) {
  const router = useRouter();
  const { t } = useT();
  const [params, setParams] = useState<Draft>(toDraft(version.parameters));
  const [name, setName] = useState(t("Référence"));
  const [horizonH, setHorizonH] = useState(
    String(study.model.default_horizon_s / 3600),
  );
  const [method, setMethod] = useState(study.model.default_method);
  const { pending, error, run } = useSubmit();
  // Horizon et méthode d'intégration n'ont de sens que pour un modèle dynamique.
  const timeBased = study.model.axis === "time";
  const valid =
    draftIsValid(study.model.parameters, params) &&
    (!timeBased || Number(horizonH.replace(",", ".")) > 0);
  return (
    <Panel title={t("Nouveau scénario sur la version {n}", { n: version.number })}>
      <form
        className="flex flex-col gap-5"
        onSubmit={(e) => {
          e.preventDefault();
          const values = parseDraft(params);
          // Seules les valeurs modifiées sont enregistrées : le scénario reste lisible.
          const overrides = Object.fromEntries(
            Object.entries(values).filter(
              ([k, x]) => x !== version.parameters[k],
            ),
          );
          void run(async () => {
            const s = await api<Scenario>(
              `/study-versions/${version.id}/scenarios`,
              {
                method: "POST",
                body: {
                  name,
                  overrides,
                  settings: timeBased
                    ? {
                        horizon_s: Number(horizonH.replace(",", ".")) * 3600,
                        method,
                      }
                    : {},
                },
              },
            );
            await onCreated();
            const r = await api<RunSummary>(`/scenarios/${s.id}/runs`, {
              method: "POST",
            });
            router.push(`/runs/${r.id}`);
          });
        }}
      >
        <ErrorAlert error={error} />
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label={t("Nom du scénario")}>
            {(p) => (
              <input
                {...p}
                required
                maxLength={200}
                className={inputClass}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            )}
          </Field>
          {timeBased && (
            <>
              <Field label={t("Horizon (h)")}>
                {(p) => (
                  <input
                    {...p}
                    inputMode="decimal"
                    required
                    className={`${inputClass} tabular`}
                    value={horizonH}
                    onChange={(e) => setHorizonH(e.target.value)}
                  />
                )}
              </Field>
              <Field
                label={t("Méthode d'intégration")}
                hint={t("Par défaut pour ce modèle : {m}.", { m: study.model.default_method })}
              >
                {(p) => (
                  <select
                    {...p}
                    className={inputClass}
                    value={method}
                    onChange={(e) => setMethod(e.target.value)}
                  >
                    {METHODS.map((m) => (
                      <option key={m}>{m}</option>
                    ))}
                  </select>
                )}
              </Field>
            </>
          )}
        </div>
        <details>
          <summary className="cursor-pointer font-medium">
            {t("Modifier des paramètres pour ce scénario")}
          </summary>
          <div className="mt-4">
            <QuantityFields
              variables={study.model.parameters}
              draft={params}
              onChange={setParams}
            />
          </div>
        </details>
        <div>
          <Button type="submit" disabled={pending || !valid}>
            <span aria-hidden="true">▶</span> {t("Créer et simuler")}
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function ScenarioItem({
  scenario,
  versions,
}: {
  scenario: Scenario;
  versions: Version[];
}) {
  const router = useRouter();
  const { t, fmt, fmtDate } = useT();
  const runs = useResource<RunSummary[]>(`/scenarios/${scenario.id}/runs`);
  const { pending, error, run } = useSubmit();
  const number = versions.find(
    (v) => v.id === scenario.study_version_id,
  )?.number;
  const changes = Object.entries(scenario.overrides);
  return (
    <li className="rounded-md border border-border-subtle p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-semibold">{scenario.name}</h3>
          <p className="text-text-muted">
            {t("Version {n}", { n: number ?? "" })} ·{" "}
            {changes.length === 0
              ? t("paramètres de la version")
              : changes.map(([k, x]) => `${k} = ${fmt(x)}`).join(", ")}
          </p>
        </div>
        <Button
          variant="secondary"
          disabled={pending}
          onClick={() =>
            void run(async () => {
              const r = await api<RunSummary>(
                `/scenarios/${scenario.id}/runs`,
                { method: "POST" },
              );
              router.push(`/runs/${r.id}`);
            })
          }
        >
          <span aria-hidden="true">▶</span> {t("Relancer")}
        </Button>
      </div>
      <ErrorAlert error={error} />
      {runs.data && runs.data.length > 0 && (
        <ul className="mt-2 flex flex-col gap-1">
          {runs.data.slice(0, 5).map((r) => (
            <li key={r.id} className="flex flex-wrap gap-3">
              <RunStatusBadge status={r.status} />
              <Link href={`/runs/${r.id}`} className="text-primary underline">
                {t("Run du {date}", { date: fmtDate(r.queued_at) })}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

// Étude avancée : spécification éditée dans l'arbre du modèle, enregistrée en nouvelle version,
// puis lancée (scénario « Base » sans modification).
function AdvancedStudy({
  study,
  onSaved,
}: {
  study: StudyDetail;
  onSaved: () => void;
}) {
  const router = useRouter();
  const { t, fmtDate } = useT();
  const latest = study.latest_version;
  const saved = JSON.stringify(latest.spec);
  const [draft, setDraft] = useState(latest.spec as Record<string, never>);
  const [comment, setComment] = useState("");
  const dirty = JSON.stringify(draft) !== saved;
  const { pending, error, run } = useSubmit();
  return (
    <div className="flex flex-col gap-6">
      <div>
        <Breadcrumb
          items={[
            { label: t("Projets"), href: "/projets" },
            { label: t("Projet"), href: `/projets/${study.project_id}` },
            { label: `${study.name} · version ${latest.number}` },
          ]}
        />
        <h1 className="text-2xl font-semibold">{study.name}</h1>
        <p className="text-text-muted">
          {t("Étude avancée ({kind})", { kind: study.model_id.replace("spec:", "") })} ·{" "}
          {t("version {n} du {date}", { n: latest.number, date: fmtDate(latest.created_at) })}
          {latest.comment && ` · « ${latest.comment} »`}
        </p>
      </div>
      <ErrorAlert error={error} />
      <Panel title={t("Modèle")}>
        <SpecEditor spec={draft} onChange={(s) => setDraft(s as Record<string, never>)} />
      </Panel>
      <div className="flex flex-wrap items-end gap-3">
        <Field label={t("Commentaire de version")}>
          {(p) => (
            <input
              {...p}
              className={inputClass}
              maxLength={500}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
            />
          )}
        </Field>
        <Button
          disabled={!dirty || pending}
          onClick={() =>
            void run(async () => {
              await api(`/studies/${study.id}/spec-versions`, {
                method: "POST",
                body: { spec: draft, comment },
              });
              setComment("");
              onSaved();
            })
          }
        >
          {t("Enregistrer la version {n}", { n: latest.number + 1 })}
        </Button>
        <Button
          variant="secondary"
          disabled={dirty || pending}
          title={dirty ? t("Enregistrez d'abord vos modifications") : undefined}
          onClick={() =>
            void run(async () => {
              const s = await api<Scenario>(
                `/study-versions/${latest.id}/scenarios`,
                { method: "POST", body: { name: "Base" } },
              );
              const r = await api<RunSummary>(`/scenarios/${s.id}/runs`, {
                method: "POST",
              });
              router.push(`/runs/${r.id}`);
            })
          }
        >
          {t("Lancer le calcul")}
        </Button>
        {dirty && (
          <p className="text-sm text-text-muted" role="status">
            {t("Modifications non enregistrées.")}
          </p>
        )}
      </div>
    </div>
  );
}
