"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { CopilotPanel } from "@/components/CopilotPanel";
import { api, useResource } from "@/lib/client";
import { LanguageSwitch, useT } from "@/lib/i18n/client";
import { msg } from "@/lib/i18n/core";
import type { Me } from "@/lib/types";

const NAV = [
  { href: "/projets", label: msg("Projets") },
  { href: "/bibliotheque", label: msg("Bibliothèque de modèles") },
];

export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { t } = useT();
  const [copilot, setCopilot] = useState(false);
  const { data: me } = useResource<Me>("/me");
  const org = me?.memberships.find(
    (m) => m.organization_id === me.active_organization_id,
  );
  return (
    <>
      <header className="sticky top-0 z-10 flex h-14 items-center justify-between gap-2 border-b border-border-subtle bg-surface px-4">
        <Link href="/projets" className="font-semibold tracking-wide">
          Matprocess
        </Link>
        <div className="flex items-center gap-1 text-sm sm:gap-3">
          {org && (
            <span className="hidden text-text-muted sm:inline">
              {org.organization_name}
            </span>
          )}
          {me && <span className="hidden sm:inline">{me.name}</span>}
          <button
            type="button"
            aria-expanded={copilot}
            className="min-h-9 rounded-md border border-border-input px-2 sm:px-3"
            onClick={() => setCopilot(!copilot)}
          >
            {t("Copilote")}
          </button>
          <LanguageSwitch />
          <button
            type="button"
            className="min-h-9 rounded-md border border-border-input px-2 sm:px-3"
            onClick={async () => {
              await api("/auth/logout", { method: "POST" }).catch(
                () => undefined,
              );
              router.push("/connexion");
            }}
          >
            {t("Se déconnecter")}
          </button>
        </div>
      </header>
      <div className="flex flex-1 flex-col md:flex-row">
        <nav
          aria-label={t("Principale")}
          className="border-b border-border-subtle p-3 md:w-56 md:border-r md:border-b-0"
        >
          <ul className="flex gap-1 md:flex-col">
            {NAV.map((item) => {
              const current = pathname.startsWith(item.href);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    aria-current={current ? "page" : undefined}
                    className={`block min-h-9 rounded-md px-3 py-2 ${current ? "bg-bg font-semibold text-primary" : "hover:bg-bg"}`}
                  >
                    {t(item.label)}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
        <main id="contenu" className="min-w-0 flex-1 p-4 md:p-6">
          {children}
        </main>
        {copilot && <CopilotPanel onClose={() => setCopilot(false)} />}
      </div>
    </>
  );
}
