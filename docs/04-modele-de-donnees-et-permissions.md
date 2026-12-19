# 04 — Modèle de données initial et modèle de permissions

> Livrable 5 · Statut : **proposition à valider**. PostgreSQL 17, identifiants UUID v7 (triables dans le temps, non devinables).

## 1. Principes

- **Isolation tenant :** toute table métier porte `organization_id NOT NULL`. Une politique RLS (`organization_id = current_setting('app.org_id')::uuid`) s'applique en plus des contrôles applicatifs. L'application se connecte avec un rôle **sans** `BYPASSRLS`.
- **Immutabilité scientifique :** `twin_versions`, `model_definitions` et `simulation_runs` ne sont jamais modifiés après création. Toute modification crée une nouvelle ligne.
- **Gros volumes hors base :** les séries de résultats et les fichiers importés vivent dans le stockage objet (Parquet, fichiers bruts). La base ne garde que les métadonnées, les résumés et les clés d'accès.
- **Suppression :** `deleted_at` (suppression douce) sur les objets utilisateur, puis purge planifiée selon la politique de conservation.

## 2. Schéma entité-relation

```mermaid
erDiagram
  users ||--o{ memberships : ""
  organizations ||--o{ memberships : ""
  organizations ||--o{ projects : ""
  organizations ||--|| subscriptions : ""
  projects ||--o{ twins : ""
  model_definitions ||--o{ twin_versions : "instancie"
  twins ||--o{ twin_versions : ""
  twin_versions ||--o{ scenarios : ""
  scenarios ||--o{ simulation_runs : ""
  projects ||--o{ datasets : ""
  datasets ||--o{ dataset_mappings : ""
  twin_versions ||--o{ dataset_mappings : ""
  simulation_runs ||--o{ reports : ""
  organizations ||--o{ audit_events : ""
  organizations ||--o{ usage_records : ""
  projects ||--o{ ai_conversations : ""
```

## 3. Tables

### Identité et tenants
| Table | Colonnes clés | Notes |
|---|---|---|
| `users` | id, email (citext unique), password_hash (Argon2id), email_verified_at, mfa_secret_enc, locale, unit_system, created_at | Pas d'`organization_id` : un utilisateur peut appartenir à plusieurs organisations |
| `sessions` | id, user_id, token_hash (SHA-256 du jeton opaque), active_org_id, created_at, last_seen_at, expires_at, ip, user_agent | Le jeton en clair n'est jamais stocké |
| `auth_tokens` | id, user_id, purpose (verify_email · reset_password · invite), token_hash, expires_at, used_at | Usage unique |
| `organizations` | id, name, slug, region, created_at | — |
| `memberships` | organization_id, user_id, role (owner · admin · engineer · analyst · viewer), invited_by, created_at | PK composite |
| `invitations` | id, organization_id, email, role, token_hash, expires_at, accepted_at | — |

### Cœur métier
| Table | Colonnes clés | Notes |
|---|---|---|
| `projects` | id, organization_id, name, sector, description, created_by, timestamps, deleted_at | — |
| `model_definitions` | id, key (ex. `tank.heated`), version (semver), level (equipment · process), sector_tags[], spec (JSONB : variables, unités, bornes, équations LaTeX, hypothèses, références), sim_core_version, status (draft · validated · deprecated) | **Globale** (bibliothèque plateforme, sans `organization_id`), en lecture seule pour les tenants. Les modèles privés d'organisation viendront plus tard |
| `twins` | id, organization_id, project_id, name, kind (equipment · process), current_version_id, timestamps | — |
| `twin_versions` | id, organization_id, twin_id, number, model_definition_id (null si procédé), flowsheet (JSONB : nœuds, arêtes, courants), parameters (JSONB valeurs + unités), created_by, created_at, comment | Immuable |
| `scenarios` | id, organization_id, twin_version_id, name, overrides (JSONB), initial_conditions, horizon, solver_settings, created_by, origin (user · copilot_draft) | — |
| `simulation_runs` | id, organization_id, scenario_id, status (queued · running · succeeded · failed · timeout · cancelled), inputs_snapshot (JSONB complet), model_fingerprint, sim_core_version, solver_report (JSONB : méthode, pas, nfev, messages), domain_warnings[], result_summary (JSONB), result_uri, cpu_seconds, queued_at, started_at, finished_at, requested_by | Le snapshot rend le run rejouable même si le scénario change ensuite |
| `run_comparisons` | id, organization_id, run_ids[], name, created_by | — |

### Données
| Table | Colonnes clés | Notes |
|---|---|---|
| `datasets` | id, organization_id, project_id, filename, content_hash, size_bytes, row_count, columns (JSONB : nom, type détecté, unité), quality_report (JSONB : manquants, aberrants), raw_uri, parquet_uri, uploaded_by | Le fichier brut est conservé pour l'audit |
| `dataset_mappings` | id, organization_id, dataset_id, twin_version_id, mapping (JSONB colonne → variable + unité source), time_column | — |
| `calibrations` (P1) | id, organization_id, twin_version_id, dataset_mapping_id, fitted_params (valeurs, IC 95 %), metrics (RMSE…), identifiability_warnings, run_id | — |

### IA, rapports, exploitation
| Table | Colonnes clés |
|---|---|
| `ai_conversations` | id, organization_id, project_id, user_id, provider, model, created_at |
| `ai_messages` | id, organization_id, conversation_id, role, content, tool_calls (JSONB), tool_results_refs[], tokens_in, tokens_out |
| `reports` | id, organization_id, run_ids[], template, status, pdf_uri, created_by, created_at |
| `subscriptions` | organization_id, plan (explorer · engineer · professional · enterprise), limits (JSONB), period_start, period_end, external_ref (Stripe, plus tard) |
| `usage_records` | id, organization_id, kind (cpu_seconds · ai_tokens · storage_bytes · runs), quantity, occurred_at, ref_id |
| `audit_events` | id, organization_id, actor_user_id, action, target_type, target_id, ip, metadata (JSONB), occurred_at — **en ajout seul** : aucun `UPDATE` ni `DELETE` pour le rôle applicatif |

## 4. Modèle de permissions (RBAC)

| Action | Owner | Admin | Engineer | Analyst | Viewer |
|---|:-:|:-:|:-:|:-:|:-:|
| Gérer l'abonnement, supprimer l'organisation | ✅ | — | — | — | — |
| Inviter, retirer des membres, changer les rôles | ✅ | ✅ (sauf Owner) | — | — | — |
| Créer, modifier, supprimer des projets | ✅ | ✅ | ✅ | — | — |
| Créer, modifier des jumeaux et scénarios | ✅ | ✅ | ✅ | — | — |
| Lancer des simulations | ✅ | ✅ | ✅ | ✅ | — |
| Importer des données, calibrer | ✅ | ✅ | ✅ | ✅ | — |
| Utiliser le copilote | ✅ | ✅ | ✅ | ✅ | lecture seule |
| Consulter projets, runs, rapports | ✅ | ✅ | ✅ | ✅ | ✅ |
| Générer, exporter des rapports | ✅ | ✅ | ✅ | ✅ | ✅ |
| Consulter le journal d'audit | ✅ | ✅ | — | — | — |

**Règles d'application :**
- Les permissions sont vérifiées **côté serveur**, sur chaque requête, par une dépendance FastAPI `require(permission, resource)`. Celle-ci charge la ressource *filtrée par organisation* avant toute action, ce qui protège contre l'IDOR et le BOLA.
- Une ressource d'une autre organisation renvoie **404**, et non 403, pour ne pas révéler son existence.
- Le copilote agit avec les permissions de l'utilisateur qui l'emploie, jamais au-delà.
- Les permissions par projet (ACL fines) viendront plus tard. Le schéma `memberships` le permettra via une table `project_members`, sans migration destructive.

## 5. Quotas par plan (valeurs de départ, à ajuster après mesure des coûts réels)

| Limite | Explorer | Engineer | Professional | Enterprise |
|---|---|---|---|---|
| Membres | 1 | 1 | 10 | sur devis |
| Projets | 2 | 20 | illimité* | illimité* |
| Jumeaux | 3 | 50 | illimité* | illimité* |
| Secondes CPU / mois | 300 | 5 000 | 30 000 | sur devis |
| Jetons IA / mois | faible | moyen | élevé | sur devis |
| Stockage | 100 Mo | 5 Go | 50 Go | sur devis |
| Import de données, calibration | — | ✅ | ✅ | ✅ |

\* « illimité » avec garde-fou technique anti-abus.

Ces valeurs sont des **hypothèses de travail**, pas des engagements commerciaux.
