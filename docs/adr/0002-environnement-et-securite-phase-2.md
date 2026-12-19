# ADR 0002 — Environnement de développement et choix de sécurité de la phase 2

- **Statut :** acceptée
- **Date :** 2026-12-19
- **Décideur :** responsable produit (PostgreSQL dans WSL) ; agent IA pour les choix techniques, soumis à revue

## Contexte

Le contrôle des applications de Windows (Smart App Control) bloque les modules Python compilés non reconnus (`psycopg`, `mypy`). Docker n'est pas installé ; le responsable produit a préféré PostgreSQL dans WSL à Docker Desktop (licence propriétaire, droits administrateur).

## Décisions

| # | Décision | Conséquence |
|---|---|---|
| 1 | **Le backend Python tourne dans WSL Ubuntu** (`sh wsl-run.sh <commande>`), environnement dans `~/.venvs/industria-twin` | Même système que la CI (Linux) ; le `.venv` Windows ne sert plus qu'aux outils sans module compilé bloqué |
| 2 | **PostgreSQL 17 installé dans WSL** (dépôt officiel PGDG) ; `infra/compose.yaml` reste disponible pour qui a Docker | Rôles et bases créés par `infra/init-roles.sql`, identique en CI |
| 3 | **Deux rôles PostgreSQL** : `industria_owner` (migrations) et `industria_app` (application, sans `BYPASSRLS`, sans `UPDATE`/`DELETE` sur le journal d'audit) | La RLS s'applique réellement à l'application ; le journal d'audit est en ajout seul au niveau de la base |
| 4 | **Contexte RLS par transaction** (`set_config(..., true)` pour `app.user_id` et `app.org_id`) | Aucune fuite de contexte entre requêtes partageant une connexion du pool |
| 5 | **Accès hors organisation par fonctions `SECURITY DEFINER` étroites** (`invitation_org`, `login_failures`) | Pas de politique RLS élargie pour deux besoins ponctuels |
| 6 | **CSRF : en-tête `X-Requested-With: industria` exigé** sur toute requête non sûre, en plus du cookie `SameSite=Lax` | Un autre site ne peut pas l'envoyer sans pré-requête CORS, que l'API n'autorise pas |
| 7 | **Limitation des tentatives de connexion stockée en base** (événements d'audit `auth.login_failed`) : 5 par compte, 20 par IP, sur 15 minutes | Fonctionne avec plusieurs instances d'API, sans Redis |
| 8 | **Inscription sans révélation de compte** : réponse 202 identique, e-mail différent selon le cas ; connexion seulement après vérification de l'adresse | Pas d'énumération des comptes par l'inscription ni par la connexion |

## Limites connues (à traiter avant la mise en ligne)

- Les e-mails sont seulement journalisés (`LogMailer`) : un fournisseur hébergé en UE reste à brancher.
- L'adresse IP est celle de la connexion directe : derrière un proxy, lire l'en-tête de confiance.
- Pas de limitation de débit générale de l'API (seule la connexion est limitée).
- Pas de vérification des mots de passe compromis (liste HIBP) ; seule la longueur (12–128) est imposée.
- La table `users` n'est pas sous RLS : elle est lue par e-mail à la connexion ; l'application n'expose que les membres de l'organisation courante.
