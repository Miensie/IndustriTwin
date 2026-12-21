"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import {
  Breadcrumb,
  Button,
  ErrorAlert,
  Field,
  Loading,
  Panel,
  inputClass,
  useSubmit,
} from "@/components/ui";
import { SECTORS, api, fmtDate, useResource } from "@/lib/client";
import type { ModelCard, Project, Study } from "@/lib/types";

export default function ProjectPage() {
  const router = useRouter();
  const { id } = useParams<{ id: string }>();
  const { data: project, error: projectError } = useResource<Project>(
    `/projects/${id}`,
  );
  const { data: studies } = useResource<Study[]>(`/projects/${id}/studies`);
  const { data: models } = useResource<ModelCard[]>("/library/models");
  const [modelId, setModelId] = useState<string>("");
  const { pending, error, run } = useSubmit();
  if (projectError) return <ErrorAlert error={projectError} />;
  if (!project || !studies || !models) return <Loading />;
  const chosen = models.find((m) => m.id === (modelId || models[0]?.id));
  return (
    <div className="flex max-w-5xl flex-col gap-6">
      <div>
        <Breadcrumb
          items={[
            { label: "Projets", href: "/projets" },
            { label: project.name },
          ]}
        />
        <h1 className="text-2xl font-semibold">{project.name}</h1>
        <p className="text-text-muted">{SECTORS[project.sector]}</p>
      </div>
      <Panel title="Études">
        {studies.length === 0 ? (
          <p>
            Ce projet n&apos;a pas encore d&apos;étude. Créez-en une à partir de
            la bibliothèque.
          </p>
        ) : (
          <ul className="divide-y divide-border-subtle">
            {studies.map((t) => (
              <li key={t.id} className="py-2">
                <Link
                  href={`/etudes/${t.id}`}
                  className="font-semibold text-primary underline-offset-2 hover:underline"
                >
                  {t.name}
                </Link>
                <span className="text-text-muted">
                  {" "}
                  ·{" "}
                  {models.find((m) => m.id === t.model_id)?.title ??
                    t.model_id}{" "}
                  · version {t.latest_version.number} · créé le{" "}
                  {fmtDate(t.created_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <Panel title="Nouvelle étude">
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            const f = Object.fromEntries(new FormData(e.currentTarget));
            void run(async () => {
              const t = await api<Study>(`/projects/${id}/studies`, {
                method: "POST",
                body: f,
              });
              router.push(`/etudes/${t.id}`);
            });
          }}
        >
          <ErrorAlert error={error} />
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Nom de l'étude"
              hint="Par exemple le repère de l'équipement : Cuve T-101."
            >
              {(p) => (
                <input
                  {...p}
                  name="name"
                  required
                  maxLength={200}
                  className={inputClass}
                />
              )}
            </Field>
            <Field label="Modèle de la bibliothèque">
              {(p) => (
                <select
                  {...p}
                  name="model_id"
                  className={inputClass}
                  value={chosen?.id}
                  onChange={(e) => setModelId(e.target.value)}
                >
                  {models.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.title}
                    </option>
                  ))}
                </select>
              )}
            </Field>
          </div>
          {chosen && <p className="text-text-muted">{chosen.summary}</p>}
          <div>
            <Button type="submit" disabled={pending}>
              Créer l&apos;étude
            </Button>
          </div>
        </form>
      </Panel>
    </div>
  );
}
