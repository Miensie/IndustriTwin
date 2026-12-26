import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { copilotModel } from "./copilot-model";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// Dossier où l'API dépose les e-mails (MAIL_OUTBOX), relatif à apps/web.
const OUTBOX =
  process.env.E2E_OUTBOX ?? join(__dirname, "..", "..", "..", ".outbox");
const PASSWORD = "parcours-e2e-phrase-longue";

/** 0 violation « serious » ou « critical » (critère d'acceptation, docs/03). */
async function expectAccessible(page: Page, where: string) {
  // Next 16 diffuse <title> après la navigation : sans cette attente, axe peut passer avant.
  await expect(page).toHaveTitle(/\S/);
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const blocking = violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map(
      (v) =>
        `${v.id} (${v.impact}) : ${v.help}\n  ${v.nodes.map((n) => n.target.join(" ")).join("\n  ")}`,
    );
  expect(blocking, `Accessibilité, ${where}`).toEqual([]);
}

/** Lien du dernier e-mail envoyé à `to` dont le sujet contient `subject`. */
async function linkFromOutbox(to: string, subject: string): Promise<string> {
  for (let attempt = 0; attempt < 50; attempt++) {
    const mails = readdirSync(OUTBOX, { withFileTypes: true })
      .filter((f) => f.isFile())
      .map(
        (f) =>
          JSON.parse(readFileSync(join(OUTBOX, f.name), "utf-8")) as {
            to: string;
            subject: string;
            body: string;
          },
      )
      .filter((m) => m.to === to && m.subject.includes(subject));
    const match = mails.at(-1)?.body.match(/https?:\/\/\S+/);
    if (match) return new URL(match[0]).pathname + new URL(match[0]).search;
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`Aucun e-mail « ${subject} » pour ${to} dans ${OUTBOX}`);
}

async function waitForRun(page: Page) {
  // Un run en échec s'affiche en alerte : la chercher aussi, pour que le test montre l'erreur.
  await expect(
    page
      .getByRole("status")
      .or(page.getByRole("alert"))
      .filter({ hasText: /Réussi|Échec|Délai/ }),
  ).toContainText("Réussi", {
    timeout: 90_000,
  });
}

test("parcours complet : compte, étude, deux scénarios, comparaison, exports", async ({
  page,
}, info) => {
  const email = `e2e-${info.project.name}-${Date.now()}@example.com`;

  await page.goto("/inscription");
  await expectAccessible(page, "inscription");
  await page.getByLabel("Nom complet").fill("Ingénieure E2E");
  await page.getByLabel("Adresse e-mail").fill(email);
  await page.getByLabel("Nom de votre organisation").fill("Labo E2E");
  await page.getByLabel("Mot de passe", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Créer mon compte" }).click();
  await expect(
    page.getByRole("heading", { name: "Vérifiez votre boîte de réception" }),
  ).toBeVisible();

  await page.goto(await linkFromOutbox(email, "Confirmez"));
  await expectAccessible(page, "vérification d'e-mail");
  await page.getByRole("button", { name: "Confirmer mon adresse" }).click();
  await expect(page.getByText("Adresse confirmée")).toBeVisible();

  await page.goto("/connexion");
  await expectAccessible(page, "connexion");
  await page.getByLabel("Adresse e-mail").fill(email);
  await page.getByLabel("Mot de passe", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(
    page.getByRole("heading", { name: "Projets", level: 1 }),
  ).toBeVisible();
  await expectAccessible(page, "projets");

  await page.getByLabel("Nom du projet").fill("Pasteurisation E2E");
  await page.getByRole("button", { name: "Créer le projet" }).click();
  await expect(
    page.getByRole("heading", { name: "Pasteurisation E2E", level: 1 }),
  ).toBeVisible();
  await expectAccessible(page, "projet");

  await page.getByLabel("Nom de l'étude").fill("Cuve T-101");
  await page.getByRole("button", { name: "Créer l'étude" }).click();
  await expect(
    page.getByRole("heading", { name: "Cuve T-101", level: 1 }),
  ).toBeVisible();
  await expectAccessible(page, "studio");

  // Scénario de référence.
  await page.getByRole("button", { name: "Créer et simuler" }).click();
  await waitForRun(page);
  await expect(page.getByRole("figure")).toHaveCount(1);
  await expectAccessible(page, "résultats");

  // Second scénario : chauffe portée à 80 kW.
  await page
    .getByRole("navigation", { name: "Fil d'Ariane" })
    .getByRole("link", { name: "Cuve T-101" })
    .click();
  await page.getByLabel("Nom du scénario").fill("Chauffe 80 kW");
  await page.getByText("Modifier des paramètres pour ce scénario").click();
  await page
    .getByLabel(/Puissance de chauffe/)
    .nth(1)
    .fill("80000");
  await page.getByRole("button", { name: "Créer et simuler" }).click();
  await waitForRun(page);
  const runUrl = page.url();

  // Comparaison avec la référence.
  await page.getByRole("button", { name: "Comparer" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(
    "Comparaison",
  );
  const changes = page.getByRole("table", { name: "Entrées qui diffèrent" });
  await expect(changes.getByRole("row")).toHaveCount(2); // en-tête + Q_heat
  await expect(changes).toContainText("Q_heat");
  await expectAccessible(page, "comparaison");

  // Exports : CSV et rapport PDF.
  const runId = runUrl.split("/runs/")[1];
  const csv = await page.request.get(`/api/runs/${runId}/export.csv`);
  expect(csv.ok()).toBe(true);
  expect((await csv.text()).split("\n")[0]).toBe("t [s],T [K]\r");
  const pdf = await page.request.get(`/api/runs/${runId}/report.pdf`);
  expect(pdf.headers()["content-type"]).toBe("application/pdf");
  expect((await pdf.body()).subarray(0, 4).toString()).toBe("%PDF");

  // Échangeur M2 : modèle stationnaire, profils le long de x et vue 3D.
  await page
    .getByRole("navigation", { name: "Fil d'Ariane" })
    .getByRole("link", { name: "Projets" })
    .click();
  await page.getByRole("link", { name: "Pasteurisation E2E" }).click();
  await page.getByLabel("Nom de l'étude").fill("Échangeur E-201");
  await page
    .getByLabel("Modèle de la bibliothèque")
    .selectOption({ label: "Échangeur thermique contre-courant (ε-NTU)" });
  // Échec intermittent en CI ici (2026-12-21) : vérifie que le formulaire n'a pas été vidé.
  await expect(page.getByLabel("Nom de l'étude")).toHaveValue(
    "Échangeur E-201",
  );
  await page.getByRole("button", { name: "Créer l'étude" }).click();
  await expect(page).toHaveURL(/\/etudes\//);
  await expect(
    page.getByRole("heading", { name: "Échangeur E-201", level: 1 }),
  ).toBeVisible();
  await expect(page.getByLabel("Horizon (h)")).toHaveCount(0);
  await page.getByRole("button", { name: "Créer et simuler" }).click();
  await waitForRun(page);
  await expect(
    page.getByRole("table", { name: "Grandeurs calculées" }),
  ).toContainText("Puissance");
  const position = page.getByLabel("Position le long de l'échangeur");
  await position.focus();
  await page.keyboard.press("End");
  await expect(page.getByText(/^x = 3 m : fluide chaud/)).toBeVisible();
  await expectAccessible(page, "résultats M2 et vue 3D");

  // Étude avancée : modèle de départ, valeur modifiée dans l'arbre, version 2, calcul.
  await page
    .getByRole("navigation", { name: "Fil d'Ariane" })
    .getByRole("link", { name: "Projets" })
    .click();
  await page.getByRole("link", { name: "Pasteurisation E2E" }).click();
  await page.getByLabel("Intitulé de l'étude avancée").fill("Cinétique E2E");
  await page.getByLabel("Point de départ").selectOption("cinetique");
  await page.getByRole("button", { name: "Créer depuis le point de départ" }).click();
  await expect(
    page.getByRole("heading", { name: "Cinétique E2E", level: 1 }),
  ).toBeVisible();
  const tree = page.getByRole("navigation", { name: "Arbre du modèle" });
  await tree.getByRole("button", { name: "Espèces" }).click();
  await page.getByRole("group", { name: "A" }).getByLabel("Valeur").fill("20");
  await page.getByRole("group", { name: "A" }).getByLabel("Source").selectOption("user");
  await expectAccessible(page, "éditeur d'étude avancée");
  await page.getByRole("button", { name: "Enregistrer la version 2" }).click();
  await expect(page.getByText(/version 2 du/)).toBeVisible();
  await page.getByRole("button", { name: "Lancer le calcul" }).click();
  await waitForRun(page);
  await expect(page.getByRole("figure")).toHaveCount(2); // concentrations, puis température
  await expectAccessible(page, "run d'étude avancée");

  // Éléments finis : D5, le moule, calculé puis son champ de température affiché.
  await page
    .getByRole("navigation", { name: "Fil d'Ariane" })
    .getByRole("link", { name: "Projets" })
    .click();
  await page.getByRole("link", { name: "Pasteurisation E2E" }).click();
  await page.getByLabel("Intitulé de l'étude avancée").fill("Moule E2E");
  await page.getByLabel("Point de départ").selectOption("moule");
  await page.getByRole("button", { name: "Créer depuis le point de départ" }).click();
  await expect(page.getByRole("heading", { name: "Moule E2E", level: 1 })).toBeVisible();
  // Eau des canaux à 60 °C au lieu de 20 °C : le cours donne 37,5 s (§12.3.4).
  const moule = page.getByRole("navigation", { name: "Arbre du modèle" });
  for (const canal of ["canaux_bas", "canaux_haut"]) {
    await moule.getByRole("button", { name: `${canal} (convection)` }).click();
    await page.getByRole("group", { name: "Valeur" }).getByLabel("Valeur").fill("60");
  }
  await page.getByRole("button", { name: "Enregistrer la version 2" }).click();
  await expect(page.getByText(/\(fem\) · version 2 du/)).toBeVisible();
  await page.getByRole("button", { name: "Lancer le calcul" }).click();
  await waitForRun(page);
  await expect(page.getByRole("img", { name: /Champ « Température »/ })).toBeVisible();
  await expect(page.getByText(/^37,5 s$/)).toBeVisible();
  await expectAccessible(page, "champ éléments finis");

  // D1 dans l'interface : seuil passé à 80 °C, temps exact 4,4154 s (série de Fourier, §5.4).
  await page
    .getByRole("navigation", { name: "Fil d'Ariane" })
    .getByRole("link", { name: "Projets" })
    .click();
  await page.getByRole("link", { name: "Pasteurisation E2E" }).click();
  await page.getByLabel("Intitulé de l'étude avancée").fill("Granulé E2E");
  await page.getByLabel("Point de départ").selectOption("granule");
  await page.getByRole("button", { name: "Créer depuis le point de départ" }).click();
  await expect(page.getByRole("heading", { name: "Granulé E2E", level: 1 })).toBeVisible();
  await page
    .getByRole("navigation", { name: "Arbre du modèle" })
    .getByRole("button", { name: "Seuil" })
    .click();
  await page.getByRole("group", { name: "Valeur" }).getByLabel("Valeur").fill("80");
  await page.getByRole("button", { name: "Enregistrer la version 2" }).click();
  await expect(page.getByText(/\(heat1d\) · version 2 du/)).toBeVisible();
  await page.getByRole("button", { name: "Lancer le calcul" }).click();
  await waitForRun(page);
  await expect(page.getByText(/^4,41[56]\d* s$/)).toBeVisible();

  // Copilote : modèle de langage scripté (voir copilot-model.ts), API, worker et site réels.
  if (process.env.E2E_COPILOT) {
    const model = await copilotModel();
    try {
      const granule = page.url();
      await page.getByRole("button", { name: "Copilote" }).click();
      const panel = page.getByRole("complementary", { name: "Copilote" });
      await expectAccessible(page, "copilote, panneau vide");
      await panel
        .getByLabel("Votre message")
        .fill("Décroissance A -> à 25 °C, k = 0,01 1/s, A initial 1 mol/m³, sur 100 s.");
      await panel.getByRole("button", { name: "Envoyer" }).click();
      await expect(panel.getByText("version 1), scénario « Référence »")).toBeVisible();
      await panel.getByText("Valeurs écrites par le copilote, à vérifier").click();
      await expect(panel.getByText(/parameters\.k = 0,01 1\/s/)).toBeVisible();
      expect(page.url()).toBe(granule); // rien n'est lancé sans confirmation
      await expectAccessible(page, "copilote, lancement à confirmer");
      await panel.getByRole("button", { name: "Confirmer et lancer" }).click();
      await expect(page).not.toHaveURL(granule);
      await waitForRun(page);
      await panel.getByLabel("Votre message").fill("Que vaut A à la fin ?");
      await panel.getByRole("button", { name: "Envoyer" }).click();
      await expect(panel.getByText("A vaut 0.368 mol/m³, contre 0.42 attendu.")).toBeVisible();
      await expect(panel.getByText("à vérifier : 0.42")).toBeVisible();
      await expectAccessible(page, "copilote, réponse");
      // Téléphone : l'en-tête tient dans la largeur.
      await page.setViewportSize({ width: 390, height: 780 });
      await expect(page.getByRole("button", { name: "Se déconnecter" })).toBeInViewport({ ratio: 1 });
      await page.setViewportSize({ width: 1280, height: 720 });
      await panel.getByRole("button", { name: "Fermer" }).click();
      await expect(panel).toHaveCount(0);
      await page.goto(granule);
    } finally {
      model.close();
    }
  }

  // Anglais : bascule depuis l'en-tête, la page se recharge dans la langue choisie.
  await page.getByRole("button", { name: "English" }).click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByText(/^4\.41[56]\d* s$/)).toBeVisible(); // point décimal
  await expect(
    page.getByText("Computed quantities (SI units)").locator("visible=true"),
  ).toBeVisible();
  await expectAccessible(page, "run en anglais");
  await page
    .getByRole("navigation", { name: "Breadcrumb" })
    .getByRole("link", { name: "Projects" })
    .click();
  await expect(page.getByRole("heading", { name: "Projects", level: 1 })).toBeVisible();
  await expectAccessible(page, "projets en anglais");
  await page.getByRole("button", { name: "Français" }).click();
  await expect(page.getByRole("heading", { name: "Projets", level: 1 })).toBeVisible();
});
