# 01 — Audit de l'environnement et diagnostic technique & sécurité

> Livrables 1 et 2 · Date : 2026-12-19 · Statut : constat, aucune modification de code effectuée.

## 1. Méthode

Inspection effectuée réellement sur le poste de développement :

- inventaire du dossier projet (`C:\Mes Projets\Industrie IA twin`), fichiers cachés compris ;
- détection des outils installés et de leurs versions (commande `--version` sur chacun) ;
- ressources machine (RAM, cœurs logiques, disque libre) ;
- lecture des fichiers de configuration présents.

**Non réalisé, faute d'objet :** analyse de code, de base de données, d'authentification, d'API, de performances, de responsive. Il n'existe aucun code applicatif. Aucun scan de sécurité automatisé (SAST, dépendances, secrets) n'a été lancé : il n'y a rien à scanner.

## 2. Contenu du dépôt

| Élément | Contenu | Origine | Constat |
|---|---|---|---|
| `CLAUDE.md` | Règles d'usage du graphe de connaissances Graphify | Généré par `graphify claude install` | Aucune règle propre au projet |
| `.claude/settings.json` | 3 hooks Claude Code appelant `graphify.EXE hook-guard` | Généré par Graphify | Outil de dev local, pas de secret |
| `.vscode/extensions.json` | Recommande l'extension Claude Code | Utilisateur | — |
| Code applicatif | **Aucun** | — | Projet vierge |
| Dépôt Git | **Absent** (`git init` non effectué) | — | Pas d'historique, pas de sauvegarde distante |

**Conclusion :** projet *greenfield*. Il n'y a ni fonctionnalité à préserver ni dette technique héritée. Toutes les décisions d'architecture restent ouvertes.

## 3. Environnement de développement

| Outil | Version | Statut | Remarque |
|---|---|---|---|
| Node.js | 24.22.0 | ✅ | Compatible Next.js |
| npm | 11.19.1 | ✅ | pnpm absent (recommandé pour un monorepo, installable via `corepack`) |
| Python système | 3.15.0 | ⚠️ | Très récent : les roues binaires de SciPy, PyTorch, etc. peuvent manquer ou être instables. **Retenu : Python 3.14 géré par `uv`.** Le téléchargement de la 3.13 a échoué (GitHub inaccessible) ; la 3.14 était déjà présente, et NumPy 2.5.5, SciPy 1.18.1 et pint 0.26.2 s'y installent et s'importent (vérifié). |
| uv | 0.11.26 | ✅ | Gestionnaire Python recommandé |
| Git | 2.55 | ✅ | Dépôt à initialiser |
| VS Code | 1.151 | ✅ | — |
| WSL2 / Ubuntu | présent | ✅ | Utile pour PostgreSQL et les workers Linux |
| Docker | **absent** | ❌ | Nécessaire pour reproduire l'environnement de production (workers isolés) |
| PostgreSQL | **absent** | ❌ | À installer (WSL ou conteneur) |
| GitHub CLI (`gh`) | absent | ➖ | Optionnel |

**Ressources machine :** 7,9 Go de RAM, 4 cœurs logiques, 104 Go libres.

**Diagnostic :** 8 Go de RAM est juste pour faire tourner simultanément Docker Desktop, le serveur Next.js, FastAPI, PostgreSQL, un worker et VS Code. Recommandation : PostgreSQL installé directement dans WSL2, ou Docker Engine dans WSL2 plutôt que Docker Desktop, et un seul worker en local.

**Incidents observés pendant l'installation de Graphify, utiles pour la suite :**

1. Le bac à sable de l'agent bloque l'accès réseau des processus enfants : `uv`, `curl` et `pip` échouent tant que l'exécution n'est pas autorisée hors sandbox. Les installations de dépendances demanderont donc une autorisation.
2. Une stratégie de contrôle d'application Windows bloque `C:\ProgramData\chocolatey\bin\python3.15.exe`. Le poste a donc une politique de sécurité active à prendre en compte pour les binaires installés.
3. Le lanceur `graphify.exe` reçoit mal ses arguments depuis PowerShell, alors qu'il fonctionne depuis Bash. Contournement : `python -m graphify`.
4. Le serveur MCP du plugin Graphify a échoué à se connecter (délai dépassé) : deux intégrations Graphify coexistent, les hooks de l'outil uv et le plugin. **À rationaliser**, en n'en gardant qu'une.

## 4. Diagnostic sécurité de l'existant

| Point | Constat | Risque |
|---|---|---|
| Secrets dans le dépôt | Aucun fichier `.env`, clé ou jeton | Nul |
| Hooks `.claude/settings.json` | Exécutent un binaire local à chaque recherche ou lecture de fichier de l'agent | Faible : outil local, chemin absolu fixe. À ne pas committer si l'équipe n'utilise pas Graphify |
| Absence de Git | Aucune traçabilité ni sauvegarde | **Moyen** : perte de travail, pas d'audit des changements |
| Code applicatif | Inexistant | — |

**Actions recommandées avant tout développement**, soumises à validation :

1. `git init`, puis un `.gitignore` couvrant `.env*`, `graphify-out/`, `node_modules/`, `.venv/`, `__pycache__/`, puis un dépôt distant privé.
2. Une détection de secrets active dès le premier commit : gitleaks en pre-commit et en CI.
3. Le choix du Python projet : 3.14 via uv (fait).
4. L'installation de PostgreSQL 17 dans WSL2, et de Docker Engine dans WSL2 pour les tests d'isolation des workers.

## 5. Skills et outils disponibles dans l'environnement de l'agent

Inspectés et pertinents pour la mission :

| Étape | Skills / agents mobilisables |
|---|---|
| Conception | `spec-driven-development`, `api-and-interface-design`, `planning-and-task-breakdown`, `documentation-and-adrs` |
| Développement | `incremental-implementation`, `test-driven-development`, `source-driven-development`, `frontend-ui-engineering` |
| Qualité | `code-review-and-quality`, agents `code-reviewer`, `test-engineer` |
| Sécurité | `security-and-hardening`, agent `security-auditor`, `/security-review` |
| Accessibilité / perf | `accessibility-engineering`, agents `accessibility-auditor`, `web-performance-auditor` |
| Livraison | `ci-cd-and-automation`, `shipping-and-launch`, `observability-and-instrumentation` |
| Navigation code | Graphify, dès qu'il y aura du code à indexer |

Ces skills seront chargés au moment où leur étape commence, pas tous en même temps.
