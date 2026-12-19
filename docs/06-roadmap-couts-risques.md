# 06 — Roadmap, coûts d'exploitation, sécurité et risques

> Livrables 9, 10 et 11 · Statut : **proposition à valider**

## 1. Roadmap par étapes

Hypothèse de capacité : **un développeur assisté par l'IA, à temps plein.** Les durées sont des estimations en sprints de 2 semaines, à recalibrer après le premier sprint.

| Phase | Contenu | Sortie vérifiable | Durée estimée |
|---|---|---|---|
| **0. Fondations** | Git, monorepo, CI (lint, types, tests, gitleaks, audit des dépendances), Postgres local, squelettes Next.js + FastAPI + `sim-core`, ADR 1–6 | CI verte sur un « hello » de bout en bout | 1 sprint |
| **1. `sim-core`** | Contrat de modèle, unités, solveurs ; **M1 et M3** avec tests de validation analytique | Tests de validation passants, sans interface | 1–2 sprints |
| **2. Comptes & tenants** | Auth (Argon2id, sessions, reset, vérification e-mail), organisations, RBAC, RLS, journal d'audit, tests d'isolation | Suite de tests IDOR/BOLA passante | 2 sprints |
| **3. Prototype de bout en bout** | Projets, jumeaux depuis la bibliothèque, worker + file, run, résultats, scénarios, comparaison, export CSV, rapport PDF minimal | **Parcours 1→9 du brief fonctionnel**, test Playwright | 2–3 sprints |
| **4. MVP complet** | M4, M5 (M2 et sa vue 3D livrés) ; design system abouti ; import CSV/XLSX + superposition ; calibration simple ; éditeur de procédé acyclique ; copilote avec garde-fous ; FR/EN ; quotas | Critères d'acceptation du doc 03 §6 | 4–5 sprints |
| **5. Audit & bêta privée** | Audit sécurité (ASVS L2 ciblé, DAST), accessibilité, performance, revue scientifique externe des modèles, bêta avec 5–10 utilisateurs | Rapport d'audit, défauts résiduels listés | 2 sprints |
| **6. Commercialisation** | Stripe, pages de tarifs, CGU et DPA, support, monitoring des coûts | Premier client payant | 2 sprints |
| **Ensuite** | Live twin (passerelle edge, OPC UA/MQTT en lecture, TimescaleDB), optimisation, modèles hybrides et ML, 3D générale, FMU/Modelica, SSO, recyclages dans les procédés, jumeau d'usine | — | — |

**Total jusqu'à la bêta privée : environ 12 à 16 sprints (6 à 8 mois)** pour une personne. C'est une estimation, pas un engagement. Le risque principal de dérapage est la phase 4 : la qualité de l'éditeur de procédé et du copilote.

## 2. Estimation des coûts d'exploitation

⚠️ **Ordres de grandeur à vérifier** sur les grilles tarifaires en vigueur au moment du choix de l'hébergeur. Aucun tarif n'a été consulté en ligne pour ce document. Ces chiffres servent à dimensionner, pas à fixer des prix de vente.

### 2.1 Infrastructure (hébergeur UE, services managés)

| Poste | Bêta (≤ 50 utilisateurs) | Lancement (≤ 500 utilisateurs) |
|---|---|---|
| Frontend (PaaS ou conteneur) | 0–25 €/mois | 20–50 €/mois |
| API (1–2 instances, 1–2 vCPU) | 15–40 €/mois | 60–150 €/mois |
| Workers de simulation (2–4 vCPU, montée en charge à la demande) | 20–60 €/mois | 100–400 €/mois |
| PostgreSQL managé avec sauvegardes | 15–50 €/mois | 80–250 €/mois |
| Stockage objet + trafic sortant | < 10 €/mois | 10–50 €/mois |
| E-mail transactionnel, Sentry, monitoring | 0–30 €/mois | 50–150 €/mois |
| **Total infrastructure** | **≈ 60–215 €/mois** | **≈ 320–1 050 €/mois** |

### 2.2 Calcul scientifique
Les modèles M1–M5 coûtent typiquement de quelques dixièmes de seconde à quelques secondes de CPU par run. Le coût du calcul est donc **négligeable au MVP**. Il devient significatif avec :
- les balayages paramétriques et la calibration (des centaines de runs) ;
- l'optimisation ;
- la CFD, à facturer séparément.

D'où la mesure des **secondes CPU par organisation dès le premier jour** (`usage_records`).

### 2.3 IA (poste le plus variable)

```
coût_IA/mois ≈ Σ_utilisateurs (conversations/mois × échanges × (jetons_entrée × prix_entrée + jetons_sortie × prix_sortie))
```

- Les jetons d'entrée dominent, à cause du contexte : fiche du modèle, résultats, historique.
- **Leviers :**
  - cache de prompt pour les fiches de modèles (contexte répétitif) ;
  - routage vers un modèle léger (Haiku ou équivalent) pour les explications simples, et un modèle plus capable pour la préparation de scénarios ;
  - résumés des résultats plutôt que séries brutes ;
  - quota par plan.
- **À faire avant de fixer les prix :** mesurer en bêta les jetons réels par conversation, puis appliquer les tarifs du jour des fournisseurs retenus.

### 2.4 Ce qu'il faut mesurer pendant la bêta pour tarifer
Le coût réel par organisation et par mois (CPU, jetons, stockage), la distribution des usages (médiane, p95) et la marge cible par plan. La grille Explorer / Engineer / Professional / Enterprise sera fixée **après** ces mesures.

## 3. Plan sécurité (Secure by Design)

| Référentiel | Application concrète |
|---|---|
| OWASP ASVS 5.0 — niveau 2 ciblé | Liste de contrôle par chapitre (authentification, sessions, contrôle d'accès, validation, cryptographie, journalisation, fichiers, API), suivie dans le dépôt |
| OWASP API Security Top 10 | Tests automatisés BOLA, BFLA, exposition excessive de données, limitation de débit, SSRF (aucune URL utilisateur récupérée par le serveur au MVP) |
| CWE / SAST | Semgrep + CodeQL en CI |
| Dépendances | pip-audit, npm audit, Dependabot ; versions verrouillées (`uv.lock`, `package-lock.json`) |
| Secrets | gitleaks en pre-commit et en CI ; secrets uniquement dans le gestionnaire de l'hébergeur |
| Fichiers importés | Taille max, type vérifié par contenu (pas l'extension), parsing dans le worker et non dans l'API, XLSX lu par openpyxl en mode lecture seule (macros jamais exécutées), formules non évaluées, neutralisation des injections CSV (`=`, `+`, `-`, `@`) à l'export |
| Sessions | Jeton opaque 256 bits, `HttpOnly; Secure; SameSite=Lax`, rotation à la connexion, révocation à la déconnexion et au changement de mot de passe |
| Force brute | Limitation par IP et par compte, réponses identiques pour « compte inconnu » et « mauvais mot de passe » |
| En-têtes | CSP stricte, HSTS, `X-Content-Type-Options`, `frame-ancestors 'none'` |
| Industriel (phase Live) | IEC 62443 (zones et conduits), passerelle en connexion sortante uniquement, mTLS, certificats par site, lecture seule, journal des accès. **Le MVP ne comporte aucun connecteur industriel** |

**Format des rapports d'audit** (à chaque fin de phase) : vulnérabilité, niveau de risque (CVSS 4.0), composant, impact, preuve reproductible, recommandation, statut.

**Engagement de vocabulaire :** le produit ne sera jamais décrit comme « sécurisé », « certifié » ou « conforme » sans audit indépendant correspondant.

## 4. Analyse des risques scientifiques et industriels

| # | Risque | Gravité | Atténuation |
|---|---|---|---|
| S1 | **Utilisation hors du domaine de validité** (ex. modèle newtonien appliqué à un polymère réel) | Élevée | Bornes vérifiées avant le calcul, avertissements visibles, étiquetage « pédagogique », domaine imprimé dans chaque rapport |
| S2 | **Erreurs d'unités** | Élevée | SI en interne, pint aux frontières, analyse dimensionnelle testée par modèle |
| S3 | **Raideur et non-convergence numérique** (cinétiques, CSTR non isotherme) | Moyenne | Solveurs implicites, tolérances exposées, statut de convergence obligatoire, jamais de résultat partiel présenté comme complet |
| S4 | **Multiplicité des états stationnaires** (CSTR exothermique) | Moyenne | Signalement, balayage des conditions initiales, ne pas afficher une solution unique comme « la » réponse |
| S5 | **Paramètres par défaut pris pour des données réelles** (cinétiques de fermentation, UA, viscosité) | Élevée | Badge « valeur illustrative », source bibliographique ou « à mesurer » |
| S6 | **Calibration mal posée** (paramètres non identifiables, sur-ajustement) | Moyenne | Matrice de corrélation des paramètres, intervalles de confiance, jeu de validation séparé, avertissements |
| S7 | **Qualité des données importées** (horodatages, capteurs dérivants, trous) | Moyenne | Rapport de qualité, aucun nettoyage silencieux, choix explicites de l'utilisateur |
| S8 | **Hallucination du copilote** (chiffres inventés, équations fausses) | Élevée | Chiffres uniquement issus d'outils, citations de runs, validateur post-réponse, tests de garde-fous |
| S9 | **Procédés avec recyclage** non supportés au MVP | Faible au MVP | Éditeur limité aux graphes acycliques, avec message explicite |
| I1 | **Décisions industrielles prises sur un modèle simplifié** (responsabilité) | Élevée | Avertissements, CGU limitant la responsabilité (à rédiger par un juriste), rapports traçables |
| I2 | **Contexte réglementé** : pharma GxP (21 CFR Part 11, EU GMP Annexe 11), sécurité alimentaire | Élevée | Explicitement hors périmètre du MVP ; une offre validée GxP serait un projet à part (validation logicielle, signatures électroniques, piste d'audit qualifiée) |
| I3 | **Cybersécurité OT** lors de la connexion aux usines | Critique (phase Live) | Lecture seule, passerelle sortante, IEC 62443, conception sécurité dédiée avant toute ligne de code |
| I4 | **Confidentialité des recettes et procédés clients** (secret industriel) | Élevée | Hébergement UE, chiffrement, isolation tenant testée, pas d'entraînement de modèles IA sur les données clients (à garantir contractuellement avec les fournisseurs LLM) |
| I5 | **Souveraineté des données** (RGPD, lois extraterritoriales) | Moyenne | Choix d'hébergeur et de fournisseurs IA documentés ; option de fournisseur IA européen ou auto-hébergé pour l'offre Enterprise |
| P1 | **Périmètre trop large** (10 modules, 6 secteurs) | Élevée | MVP limité à 5 modèles et un parcours ; extension par templates sectoriels, pas par logiciels séparés |

## 5. Points nécessitant une étude scientifique avant développement

1. Le choix et la citation exacte des cas de référence de validation pour M2, M4 et M5.
2. Le modèle d'extrusion étendu : rhéologie non newtonienne, couplage thermique.
3. Le modèle de fermentation brassicole : multi-sucres, effet de la température.
4. La résolution des flowsheets avec recyclage et des DAE.
5. La méthodologie de quantification d'incertitude pour la calibration.
6. Le langage d'équations utilisateur : grammaire, vérification dimensionnelle, sécurité.
