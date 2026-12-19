# 02 — Architecture cible et choix technologiques

> Livrables 3 et 8 · Statut : **proposition à valider**. Chaque choix porte sa justification et l'alternative écartée.

## 1. Principes directeurs

1. **Monolithe modulaire d'abord.** Un seul backend Python découpé en modules aux frontières strictes, plus un processus *worker* séparé pour le calcul. Les microservices viendront seulement quand un module aura un besoin d'échelle ou d'isolation que le monolithe ne couvre pas.
2. **Le noyau scientifique est une bibliothèque pure.** `sim-core` ne dépend ni du web, ni de la base, ni de l'IA. On peut le tester, le versionner et l'auditer seul. Tout résultat numérique en sort.
3. **L'IA ne calcule jamais.** Le copilote appelle des outils backend. Les nombres qu'il présente proviennent d'exécutions réelles stockées et identifiables.
4. **Aucun code utilisateur exécuté** dans le MVP. Les modèles viennent d'une bibliothèque contrôlée. Les équations saisies par l'utilisateur sont une fonctionnalité ultérieure, avec un parseur à liste blanche.
5. **Multi-tenant dès la première table.** Chaque ligne métier porte un `organization_id`, contrôlé par l'application *et* par la sécurité au niveau des lignes de PostgreSQL (RLS).
6. **Lecture seule côté industriel.** Aucune voie d'écriture vers un équipement réel.

## 2. Vue logique

```mermaid
flowchart LR
  subgraph Client
    WEB[Next.js<br/>App web]
  end
  subgraph Plateforme["Backend — monolithe modulaire (FastAPI)"]
    direction TB
    AUTH[Auth & sessions]
    ORG[Organisations · projets · RBAC]
    TWIN[Digital Twin Core<br/>modèles · versions · flowsheets]
    DATA[Data Hub<br/>imports · séries]
    SIM[Simulation API<br/>scénarios · runs]
    AI[AI Orchestration<br/>outils · garde-fous]
    REP[Reporting]
    BILL[Quotas & entitlements]
    AUD[Audit log]
  end
  subgraph Calcul["Workers isolés"]
    W[Simulation worker<br/>sim-core · SciPy]
    RW[Report worker<br/>PDF]
  end
  PG[(PostgreSQL<br/>+ RLS)]
  S3[(Stockage objet S3<br/>résultats · fichiers)]
  LLM[[Fournisseurs LLM<br/>Anthropic · OpenAI]]

  WEB -- HTTPS, cookie de session --> Plateforme
  Plateforme --> PG
  Plateforme --> S3
  SIM -- file de jobs --> W
  REP -- file de jobs --> RW
  W --> PG
  W --> S3
  RW --> S3
  AI --> LLM
  AI -. appelle uniquement .-> TWIN & SIM & DATA
```

**Phase « Live », hors MVP :** une passerelle edge s'installe chez le client, côté OT. Elle lit en OPC UA ou MQTT et pousse vers la plateforme par une connexion sortante uniquement, en mTLS. Aucune connexion entrante vers l'usine. Les séries temporelles passent alors dans TimescaleDB, et Redis sert au pub/sub temps réel.

## 3. Découpage du code (monorepo)

```
industria-twin/
├── apps/
│   ├── web/              # Next.js (App Router), TypeScript strict
│   └── api/              # FastAPI : modules auth, orgs, twins, data, sims, ai, reports, billing, audit
│       └── worker/       # point d'entrée des workers (même code, autre processus)
├── packages/
│   ├── sim-core/         # bibliothèque scientifique pure (modèles, solveurs, unités, validation)
│   └── api-client/       # types TS générés depuis l'OpenAPI de l'API
├── docs/                 # ce dossier, ADR comprises
└── infra/                # conteneurs, CI, migrations
```

Règle de dépendance : `api` → `sim-core`, jamais l'inverse. Les modules de `api` ne s'importent qu'à travers leurs interfaces publiques (`service.py`), jamais leurs tables.

## 4. Moteur de simulation

### 4.1 Contrat d'un modèle

Chaque modèle de la bibliothèque est un objet Python versionné qui déclare :

- **les métadonnées** : identifiant, version sémantique, secteur, niveau (équipement ou procédé), références bibliographiques ;
- **les variables** : nom, symbole, unité SI, rôle (paramètre, état, entrée, sortie), bornes physiques, valeur par défaut ;
- **les équations** : forme LaTeX pour l'affichage, et la fonction qui les implémente ;
- **les hypothèses et le domaine de validité**, en texte et en bornes numériques vérifiées avant le calcul ;
- **le type de problème** : `steady` (système algébrique) ou `dynamic` (équations différentielles, avec ou sans contraintes) ;
- **les tests de validation** : solution analytique, conservation, cas de référence publié.

Le solveur reçoit ce contrat et rend un `RunResult` qui contient :

- les séries de sortie, avec leurs unités ;
- le statut de convergence et les messages du solveur ;
- les métriques numériques (nombre de pas, évaluations, tolérances) ;
- les avertissements de domaine (paramètre hors plage validée) ;
- l'empreinte du modèle (version + hash des paramètres) pour la traçabilité.

### 4.2 Solveurs (architecture interchangeable)

| Problème | Solveur MVP | Justification |
|---|---|---|
| EDO non raides | `scipy.integrate.solve_ivp` (RK45 / DOP853) | Standard, tolérances contrôlées |
| EDO raides (cinétiques) | `solve_ivp` (BDF / Radau / LSODA) | Méthodes implicites, jacobien optionnel |
| Systèmes algébriques (stationnaire) | `scipy.optimize.root` | Plusieurs méthodes, diagnostic d'échec |
| Calibration / estimation | `scipy.optimize.least_squares` | Bornes, jacobien, base de l'analyse d'incertitude |
| Optimisation de paramètres opératoires (phase 4) | `scipy.optimize.minimize` / `differential_evolution` | Contraintes explicites |
| Unités | **pint** | Conversion et vérification dimensionnelle aux frontières |

Une interface `Solver` (`solve(model, params, settings) -> RunResult`) isole SciPy. On pourra brancher plus tard :

- **FMI/FMU via FMPy** : importer des modèles Modelica exportés depuis OpenModelica ou Dymola ;
- **OpenFOAM** : jobs CFD sur des nœuds dédiés, asynchrones, facturés à part ;
- **CasADi** : optimisation dynamique.

**Rien de cela n'entre dans le MVP.**

### 4.3 Procédés (niveau 2)

- **MVP :** des flowsheets *acycliques* (chaînes d'équipements sans recyclage). Résolution séquentielle-modulaire en régime stationnaire. En dynamique, les vecteurs d'état sont assemblés en un seul système.
- **Plus tard (étude scientifique nécessaire) :** les boucles de recyclage, avec des courants de déchirure (tear streams) et une convergence par substitution ou Newton. Il faudra aussi gérer les systèmes algébro-différentiels (DAE) d'indice supérieur à 1.

### 4.4 Isolation du calcul

- Un worker par conteneur : système de fichiers en lecture seule, **aucun accès réseau sortant**, utilisateur non root.
- Chaque job tourne dans un sous-processus avec limites CPU, mémoire et durée (cgroups côté conteneur, `setrlimit` côté processus, délai dur côté file).
- Paramètres validés deux fois : par schéma (Pydantic) à l'entrée de l'API, puis par les bornes physiques du modèle dans `sim-core`.
- Un quota par organisation, contrôlé *avant* la mise en file.
- **Interdits :** `eval` et `exec`, mais aussi `sympy.sympify` et `parse_expr` sur des entrées utilisateur, car **ils appellent `eval` en interne**. Les équations utilisateur futures passeront par un parseur à grammaire fermée (AST à liste blanche).

### 4.5 File de jobs

**Choix MVP : une file adossée à PostgreSQL** (bibliothèque *procrastinate*, ou table de jobs + `SELECT … FOR UPDATE SKIP LOCKED`).

- **Pour :** un seul service stateful à opérer, sauvegarder et sécuriser. Les jobs sont transactionnels avec les données métier : pas de run « perdu » entre la base et la file.
- **Écarté pour l'instant :** Celery + Redis. Plus répandu, mais ajoute un service, et le volume du MVP (quelques milliers de jobs par jour) ne le justifie pas.
- **Bascule** vers Redis, ou un broker dédié, à l'arrivée du temps réel.

## 5. IA — couche d'orchestration

- **Côté serveur uniquement :** clés dans le gestionnaire de secrets, jamais exposées au client.
- **Abstraction fournisseur :** interface `LLMProvider` (chat, tool use, streaming), avec un adaptateur Anthropic (famille Claude 5 : Opus, Sonnet, Haiku selon la tâche) et un adaptateur OpenAI. Les modèles open source viendront plus tard, via un endpoint compatible.
- **Outils exposés au copilote**, chacun soumis aux permissions RBAC de l'utilisateur :
  - lecture : `list_models`, `get_model`, `get_run`, `compare_runs` ;
  - préparation : `draft_scenario`, qui crée un brouillon et **ne lance rien** ;
  - exécution : `run_scenario` exige une confirmation explicite dans l'interface (bouton, pas texte libre), passe par la file et les quotas normaux, et le copilote attend le statut réel.
- **Garde-fous :**
  - consigne système interdisant tout chiffre non issu d'un outil ;
  - les réponses citent l'identifiant du run source ;
  - un validateur post-réponse signale les nombres absents des sorties d'outils ;
  - journal de chaque appel d'outil ;
  - quota de jetons par organisation.
- **Injection de prompt :** les fichiers importés et les noms de variables sont des *données*. Ils sont encadrés et marqués comme non fiables dans le contexte du modèle.

## 6. Choix technologiques justifiés

| Couche | Choix | Pourquoi | Alternative écartée |
|---|---|---|---|
| Frontend | **Next.js (App Router) + React + TypeScript strict** | Écosystème mûr, rendu serveur pour landing et rapports, routage | SPA Vite pure : SEO et pages publiques moins simples |
| UI | **Tailwind + shadcn/ui (Radix)** | Composants accessibles (clavier, ARIA) possédés dans le code, pas une boîte noire | MUI : style plus générique, plus lourd |
| Éditeur de procédés | **React Flow (@xyflow/react)** | Graphe nœuds/arêtes éprouvé : glisser, connecter, sélectionner, zoomer | Canvas maison : des mois de travail |
| Graphiques | **Apache ECharts** | Gros volumes, échelles log, heatmaps, export image, thèmes clair/sombre | Plotly : bundle ~3 Mo ; Recharts : limité pour le scientifique |
| 3D | **React Three Fiber** (three.js), chargé à la demande | Standard React pour Three.js | Au MVP, seulement la vue de M2, colorée par le profil calculé (pas de 3D factice) |
| Formulaires | react-hook-form + zod | Validation client alignée sur les schémas | — |
| Types API | Génération depuis l'OpenAPI (openapi-typescript) | Une seule source de vérité backend → frontend | Types écrits à la main : dérive |
| Backend | **Python 3.14 + FastAPI + Pydantic v2** | Même langage que la pile scientifique ; OpenAPI natif | Node/Nest : obligerait un second langage pour le calcul |
| ORM / migrations | SQLAlchemy 2 + Alembic | Standard, migrations versionnées | — |
| Base | **PostgreSQL 17** | Relationnel, RLS pour l'isolation tenant, JSONB pour les specs de modèles | — |
| Séries temporelles | Postgres au MVP ; **TimescaleDB** en phase Live | Évite un second moteur tant que les volumes restent modestes | InfluxDB : second langage de requête, second système |
| Résultats de simulation | **Parquet** dans du stockage S3 + résumé en base | Colonnaire, compact, lisible par pandas/polars | Tout en base : gonfle Postgres |
| Calcul | NumPy, SciPy, pint, pandas | Référence du domaine | Polars : à envisager pour les gros imports |
| ML (phase 4) | scikit-learn ; PyTorch seulement si nécessaire | Proportionné aux besoins | — |
| PDF | WeasyPrint (HTML → PDF) dans un worker | Même gabarit HTML que l'écran | Navigateur headless : plus lourd |
| Auth | **Sessions serveur maison** : Argon2id (argon2-cffi), jeton opaque en cookie `HttpOnly; Secure; SameSite=Lax`, protection CSRF | Contrôle total, données en UE, pas de coût par utilisateur | Clerk/Auth0 : rapide mais coût par MAU et hébergement hors UE possible. **Décision à valider** ; SSO/SAML entreprise via WorkOS en phase Enterprise |
| Facturation | Stripe (Billing + Tax), *après le MVP* | Standard international, TVA | — |
| Observabilité | OpenTelemetry + Sentry | Traces API → worker, erreurs front et back | — |
| CI/CD | GitHub Actions | Gratuit pour démarrer, écosystème sécurité (CodeQL, Dependabot) | — |
| Qualité Python | ruff, mypy strict, pytest, hypothesis | Typage et tests de propriétés (conservation) | — |
| Qualité TS | ESLint, tsc strict, Vitest, Playwright | Unitaires et parcours de bout en bout | — |
| Sécurité CI | gitleaks, pip-audit, npm audit, Semgrep, ZAP (DAST) en préproduction | Couvre secrets, dépendances, SAST, DAST | — |

## 7. Hébergement — options à arbitrer

| Option | Pour | Contre |
|---|---|---|
| **A. Cloud européen (Scaleway / OVHcloud)** | Souveraineté UE, argument commercial pour l'industrie, prix bas | Écosystème managé plus restreint |
| **B. PaaS (Render / Railway / Fly) + Vercel** | Mise en route la plus rapide | Moins de contrôle réseau pour isoler les workers, données hors UE selon la région |
| **C. AWS / GCP / Azure (région UE)** | Services complets, crédibilité grands comptes | Complexité et coût d'exploitation plus élevés au démarrage |

**Recommandation :** option A ou C en région UE dès le départ. L'isolation réseau des workers et la localisation des données sont des arguments de vente auprès des industriels et de la pharma. Le frontend peut rester sur Vercel ou être servi depuis le même cloud.

## 8. Décisions à valider (ADR à rédiger)

1. Monolithe modulaire FastAPI + Next.js, monorepo.
2. File de jobs PostgreSQL au MVP (pas de Redis).
3. Authentification maison ou fournisseur managé.
4. Hébergeur et région.
5. Python 3.14 pour le projet (la 3.13 n'a pas pu être téléchargée ; la 3.14 fait tourner la pile scientifique).
6. MVP limité à des modèles de bibliothèque, sans équations saisies par l'utilisateur.
