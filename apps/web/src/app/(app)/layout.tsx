import { Suspense } from "react";
import { AppShell } from "@/components/AppShell";

// Espace connecté : rendu côté navigateur, les données viennent de l'API via /api.
export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <Suspense>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
