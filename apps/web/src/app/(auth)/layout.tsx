import Link from "next/link";
import { Suspense } from "react";
import { LanguageSwitch } from "@/lib/i18n/client";

export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <>
      <header className="flex items-center justify-between border-b border-border-subtle bg-surface px-4 py-3">
        <Link href="/" className="font-semibold tracking-wide">
          Matprocess
        </Link>
        <LanguageSwitch />
      </header>
      <main id="contenu" className="mx-auto w-full max-w-md flex-1 px-4 py-10">
        <Suspense>{children}</Suspense>
      </main>
    </>
  );
}
