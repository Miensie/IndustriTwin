"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { SOURCES } from "@/components/SpecEditor";
import { Button, ErrorAlert, Field, Loading, inputClass, useSubmit } from "@/components/ui";
import { api, useResource } from "@/lib/client";
import { useT } from "@/lib/i18n/client";
import { msg } from "@/lib/i18n/core";
import type { Conversation, ConversationSummary, CopilotAction, RunSummary } from "@/lib/types";

const TOOLS: Record<string, string> = {
  list_projects: msg("Lecture des projets"),
  list_studies: msg("Lecture des études"),
  get_study: msg("Lecture de l'étude"),
  list_library_models: msg("Lecture de la bibliothèque"),
  spec_schema: msg("Lecture du format des études"),
  check_spec: msg("Vérification du modèle"),
  create_spec_study: msg("Création d'une étude"),
  create_spec_version: msg("Nouvelle version de l'étude"),
  create_scenario: msg("Création d'un scénario"),
  list_runs: msg("Lecture des runs"),
  get_run: msg("Lecture d'un run"),
  series_at: msg("Lecture d'une courbe"),
  start_run: msg("Lancement d'un calcul"),
};

const STATUS: Record<CopilotAction["status"], { icon: string; label: string; tone: string }> = {
  done: { icon: "✓", label: msg("fait"), tone: "text-success" },
  error: { icon: "✕", label: msg("refusé"), tone: "text-danger" },
  pending: { icon: "◷", label: msg("à confirmer"), tone: "text-warning" },
  confirmed: { icon: "✓", label: msg("confirmé"), tone: "text-success" },
  cancelled: { icon: "✕", label: msg("annulé"), tone: "text-text-muted" },
};

type Quantity = { path: string; value: number; unit: string; source: string; reference?: string };

/** Grandeurs d'une spécification (valeur, unité, source), avec leur chemin. */
function quantities(node: unknown, path = ""): Quantity[] {
  if (typeof node !== "object" || node === null) return [];
  if ("value" in node && "unit" in node && "source" in node)
    return [{ ...(node as Omit<Quantity, "path">), path }];
  return Object.entries(node).flatMap(([k, v]) => quantities(v, path ? `${path}.${k}` : k));
}

/** Motifs d'un refus : texte, liste, ou { message, problems } selon l'outil. */
function reasons(output: CopilotAction["output"]): string[] {
  const error = (output as { error?: unknown } | null)?.error;
  if (typeof error === "string") return [error];
  if (Array.isArray(error)) return error.map(String);
  return (error as { problems?: string[] } | undefined)?.problems ?? [];
}

/** Copilote : panneau latéral de l'espace connecté, il reste ouvert d'une page à l'autre. */
export function CopilotPanel({ onClose }: { onClose: () => void }) {
  const { t } = useT();
  const list = useResource<ConversationSummary[]>("/copilot/conversations");
  // undefined : la dernière conversation ; null : une nouvelle.
  const [chosen, setChosen] = useState<string | null>();
  const id = chosen === undefined ? (list.data?.[0]?.id ?? null) : chosen;
  return (
    <aside
      aria-label={t("Copilote")}
      className="fixed inset-x-0 top-14 bottom-0 z-20 flex flex-col gap-3 border-border-subtle bg-surface p-4 md:sticky md:h-[calc(100vh-3.5rem)] md:w-96 md:shrink-0 md:border-l"
      onKeyDown={(e) => e.key === "Escape" && onClose()}
    >
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-base font-semibold">{t("Copilote")}</h2>
        <Button type="button" variant="secondary" onClick={onClose}>
          {t("Fermer")}
        </Button>
      </div>
      {list.data && list.data.length > 0 && (
        <select
          aria-label={t("Conversation")}
          className={inputClass}
          value={id ?? ""}
          onChange={(e) => setChosen(e.target.value || null)}
        >
          <option value="">{t("Nouvelle conversation")}</option>
          {list.data.map((c) => (
            <option key={c.id} value={c.id}>
              {c.title}
            </option>
          ))}
        </select>
      )}
      <ErrorAlert error={list.error} />
      {list.data && (
        <Chat
          id={id}
          onStarted={async (created) => {
            await list.reload();
            setChosen(created);
          }}
        />
      )}
    </aside>
  );
}

function Chat({ id, onStarted }: { id: string | null; onStarted: (id: string) => Promise<void> }) {
  const { t } = useT();
  const pathname = usePathname();
  const { data, error: loadError, reload } = useResource<Conversation>(
    id && `/copilot/conversations/${id}`,
  );
  // useResource garde l'ancienne réponse pendant un changement de conversation.
  const messages = data && data.id === id ? data.messages : [];
  const [text, setText] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const { pending, error, run } = useSubmit();
  const end = useRef<HTMLDivElement>(null);
  const count = messages.length;
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" }); // renvoie une promesse : ne pas la rendre à React
  }, [count, sent, error]);

  const send = () => {
    if (!text.trim() || pending) return;
    void run(async () => {
      setSent(text);
      try {
        const conversation =
          id ??
          (await api<ConversationSummary>("/copilot/conversations", { method: "POST" })).id;
        await api(`/copilot/conversations/${conversation}/messages`, {
          method: "POST",
          body: { text, page: pathname },
        });
        setText("");
        await (id ? reload() : onStarted(conversation));
      } finally {
        setSent(null); // en cas d'échec, le texte reste dans le champ
      }
    });
  };

  return (
    <>
      <div
        role="log"
        aria-label={t("Échanges avec le copilote")}
        tabIndex={0}
        className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto text-sm"
      >
        <ErrorAlert error={loadError} />
        {id && !data && !loadError && <Loading />}
        {!id && !sent && (
          <p className="text-text-muted">
            {t(
              "Décrivez votre problème avec les valeurs et les unités que vous connaissez. Le copilote construit le modèle ; vous vérifiez et vous lancez.",
            )}
          </p>
        )}
        {messages.map((m, i) => (
          <div key={i} className="flex flex-col gap-2">
            {m.text && <Bubble role={m.role}>{m.text}</Bubble>}
            {m.unsourced.length > 0 && (
              <p className="text-xs text-warning">
                <span aria-hidden="true">⚠ </span>
                {t("Nombres sans origine connue, à vérifier : {list}", {
                  list: m.unsourced.join(" ; "),
                })}
              </p>
            )}
            {m.actions.map((a) => (
              <Action key={a.id} action={a} onDecided={reload} />
            ))}
          </div>
        ))}
        {sent && <Bubble role="user">{sent}</Bubble>}
        {pending && <Loading label={msg("Le copilote travaille…")} />}
        <ErrorAlert error={error} />
        <div ref={end} />
      </div>
      <form
        className="flex flex-col gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <Field label={t("Votre message")} hint={t("Entrée pour envoyer, Maj+Entrée pour une nouvelle ligne.")}>
          {(props) => (
            <textarea
              {...props}
              autoFocus
              rows={3}
              maxLength={8000}
              className={inputClass}
              value={text}
              readOnly={pending}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  send();
                }
              }}
            />
          )}
        </Field>
        <Button type="submit" disabled={pending || !text.trim()}>
          {t("Envoyer")}
        </Button>
      </form>
    </>
  );
}

function Bubble({ role, children }: { role: "user" | "assistant"; children: string }) {
  const { t } = useT();
  return (
    <div className={role === "user" ? "ml-6 rounded-md bg-bg p-3" : ""}>
      <p className="text-xs font-semibold text-text-muted">
        {role === "user" ? t("Vous") : t("Copilote")}
      </p>
      <p className="break-words whitespace-pre-wrap">{children}</p>
    </div>
  );
}

function Action({ action, onDecided }: { action: CopilotAction; onDecided: () => Promise<void> }) {
  const { t, fmt } = useT();
  const router = useRouter();
  const pathname = usePathname();
  const { pending, error, run } = useSubmit();
  const status = STATUS[action.status];
  const output = (action.output ?? {}) as Record<string, string | number>;
  const problems = action.status === "error" ? reasons(action.output) : [];
  const created =
    action.status === "done" &&
    (action.tool === "create_spec_study" || action.tool === "create_spec_version");
  const studyUrl = created ? `/etudes/${output.study_id ?? action.input.study_id}` : null;
  const link = "text-primary underline underline-offset-2";
  return (
    <div className="flex flex-col gap-2 rounded-md border border-border-subtle p-2 text-xs">
      <p>
        <span className={status.tone}>
          <span aria-hidden="true">{status.icon} </span>
          {t(TOOLS[action.tool] ?? action.tool)} · {t(status.label)}
        </span>
      </p>
      {problems.length > 0 && (
        <details>
          <summary>{t("Motifs du refus")}</summary>
          <ul className="mt-1 list-disc pl-5">
            {problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </details>
      )}
      {created && (
        <details>
          <summary>{t("Valeurs écrites par le copilote, à vérifier")}</summary>
          <ul className="mt-1 flex flex-col gap-1">
            {quantities(action.input.spec).map((q) => (
              <li key={q.path} className="break-words">
                <code>{q.path}</code> = {fmt(q.value)} {q.unit} · {t(SOURCES[q.source] ?? q.source)}
                {q.reference && ` (${q.reference})`}
              </li>
            ))}
          </ul>
          <p className="mt-1 text-text-muted">
            {t("Les dimensions de la géométrie n'ont pas de source : vérifiez-les dans l'étude.")}
          </p>
        </details>
      )}
      {studyUrl &&
        (pathname === studyUrl ? (
          // Page déjà ouverte : rechargement complet pour afficher la nouvelle version.
          <a href={studyUrl} className={link}>
            {t("Recharger l'étude")}
          </a>
        ) : (
          <Link href={studyUrl} className={link}>
            {t("Ouvrir l'étude")}
          </Link>
        ))}
      {action.tool === "start_run" && action.status !== "error" && (
        <p>
          {t("{study} (version {n}), scénario « {scenario} »", {
            study: output.study,
            n: output.version,
            scenario: output.scenario,
          })}
        </p>
      )}
      {action.status === "pending" && (
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            disabled={pending}
            onClick={() =>
              void run(async () => {
                const started = await api<RunSummary>(`/copilot/actions/${action.id}/confirm`, {
                  method: "POST",
                });
                await onDecided();
                router.push(`/runs/${started.id}`);
              })
            }
          >
            {t("Confirmer et lancer")}
          </Button>
          <Button
            type="button"
            variant="secondary"
            disabled={pending}
            onClick={() =>
              void run(async () => {
                await api(`/copilot/actions/${action.id}/cancel`, { method: "POST" });
                await onDecided();
              })
            }
          >
            {t("Annuler le lancement")}
          </Button>
        </div>
      )}
      <ErrorAlert error={error} />
      {output.run_id && (
        <Link href={`/runs/${output.run_id}`} className={link}>
          {t("Voir le run")}
        </Link>
      )}
    </div>
  );
}
