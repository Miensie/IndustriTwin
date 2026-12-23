"use client";

import Link from "next/link";
import { useId, useState, type ComponentProps, type ReactNode } from "react";
import { ApiError } from "@/lib/client";
import { useT } from "@/lib/i18n/client";
import { msg, pageLocale, translate } from "@/lib/i18n/core";
import type { RunStatus } from "@/lib/types";

export function Button({
  variant = "primary",
  className = "",
  ...props
}: ComponentProps<"button"> & { variant?: "primary" | "secondary" }) {
  const look =
    variant === "primary"
      ? "bg-primary-bg text-on-primary hover:opacity-90"
      : "border border-border-input bg-surface text-text hover:bg-bg";
  return (
    <button
      className={`inline-flex min-h-9 items-center justify-center gap-2 rounded-md px-4 py-2 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-60 ${look} ${className}`}
      {...props}
    />
  );
}

/** Champ libellé ; l'erreur et l'aide sont reliées au contrôle par aria-describedby. */
export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: ReactNode;
  hint?: ReactNode;
  error?: string | null;
  children: (props: {
    id: string;
    "aria-describedby"?: string;
    "aria-invalid"?: boolean;
  }) => ReactNode;
}) {
  const id = useId();
  const described = [hint && `${id}-hint`, error && `${id}-error`]
    .filter(Boolean)
    .join(" ");
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {children({
        id,
        "aria-describedby": described || undefined,
        "aria-invalid": error ? true : undefined,
      })}
      {hint && (
        <p id={`${id}-hint`} className="text-xs text-text-muted">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="text-xs text-danger">
          <span aria-hidden="true">⚠ </span>
          {error}
        </p>
      )}
    </div>
  );
}

export const inputClass =
  "min-h-9 w-full rounded-md border border-border-input bg-surface px-3 py-2 text-sm text-text aria-[invalid=true]:border-danger";

export function ErrorAlert({
  error,
}: {
  error: { message: string; problems?: string[] } | null;
}) {
  if (!error) return null;
  return (
    <div
      role="alert"
      className="rounded-md border border-danger p-3 text-sm text-danger"
    >
      <p className="font-medium">
        <span aria-hidden="true">⚠ </span>
        {error.message}
      </p>
      {error.problems && error.problems.length > 0 && (
        <ul className="mt-1 list-disc pl-5">
          {error.problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function Panel({
  title,
  children,
  actions,
}: {
  title: string;
  children: ReactNode;
  actions?: ReactNode;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className="rounded-[10px] border border-border-subtle bg-surface p-4"
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id={id} className="text-base font-semibold">
          {title}
        </h2>
        {actions}
      </div>
      {children}
    </section>
  );
}

export function Breadcrumb({
  items,
}: {
  items: { label: string; href?: string }[];
}) {
  const { t } = useT();
  return (
    <nav aria-label={t("Fil d'Ariane")} className="mb-2 text-sm text-text-muted">
      <ol className="flex flex-wrap gap-1">
        {items.map((item, i) => (
          <li key={i} className="flex gap-1">
            {i > 0 && <span aria-hidden="true">›</span>}
            {item.href ? (
              <Link
                href={item.href}
                className="text-primary underline-offset-2 hover:underline"
              >
                {item.label}
              </Link>
            ) : (
              <span aria-current="page">{item.label}</span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

const STATUS: Record<RunStatus, { icon: string; label: string; tone: string }> =
  {
    queued: { icon: "◷", label: msg("En file"), tone: "text-text-muted" },
    running: { icon: "↻", label: msg("En cours"), tone: "text-accent" },
    succeeded: { icon: "✓", label: msg("Réussi"), tone: "text-success" },
    failed: { icon: "✕", label: msg("Échec"), tone: "text-danger" },
    timeout: { icon: "⏱", label: msg("Délai dépassé"), tone: "text-warning" },
  };

/** État d'un run : toujours icône et libellé, la couleur n'est qu'un renfort. */
export function RunStatusBadge({ status }: { status: RunStatus }) {
  const s = STATUS[status];
  const { t } = useT();
  return (
    <span className={`inline-flex items-center gap-1 font-medium ${s.tone}`}>
      <span aria-hidden="true">{s.icon}</span>
      {t(s.label)}
    </span>
  );
}

export function Loading({ label }: { label?: string }) {
  const { t } = useT();
  return (
    <p role="status" className="text-text-muted">
      {t(label ?? msg("Chargement…"))}
    </p>
  );
}

/** Mot de passe avec bouton afficher/masquer ; le collage n'est jamais bloqué. */
export function PasswordInput({
  autoComplete,
  ...props
}: ComponentProps<"input"> & { autoComplete: string }) {
  const [shown, setShown] = useState(false);
  const { t } = useT();
  return (
    <div className="flex gap-2">
      <input
        type={shown ? "text" : "password"}
        autoComplete={autoComplete}
        className={inputClass}
        {...props}
      />
      <Button
        type="button"
        variant="secondary"
        aria-pressed={shown}
        onClick={() => setShown(!shown)}
      >
        {shown ? t("Masquer") : t("Afficher")}
      </Button>
    </div>
  );
}

/** Soumission d'un formulaire : état d'attente et erreur de l'API. */
export function useSubmit() {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  async function run(action: () => Promise<void>) {
    setPending(true);
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(
        e instanceof ApiError
          ? e
          : new ApiError(0, translate(pageLocale(), "Erreur inattendue. Réessayez.")),
      );
    } finally {
      setPending(false);
    }
  }
  return { pending, error, run };
}
