import { defineConfig } from "@playwright/test";

// Les serveurs (API, worker, site) sont lancés à part : voir README, section « Tests de bout en bout ».
export default defineConfig({
  testDir: "e2e",
  timeout: 180_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    // En local, Edge déjà installé ; en CI, le Chromium téléchargé par Playwright.
    channel: process.env.CI ? undefined : "msedge",
    locale: "fr-FR",
    trace: "retain-on-failure",
  },
  // Les deux thèmes : les contrastes sont vérifiés en clair et en sombre.
  projects: [
    { name: "clair", use: { colorScheme: "light" } },
    { name: "sombre", use: { colorScheme: "dark" } },
  ],
});
