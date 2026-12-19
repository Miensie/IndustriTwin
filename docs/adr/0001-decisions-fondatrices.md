# ADR 0001 — Décisions fondatrices

- **Statut :** acceptée
- **Date :** 2026-12-19
- **Décideur :** responsable produit, sur la base du dossier [00-synthese.md](../00-synthese.md)

## Décisions

| # | Décision | Conséquence principale |
|---|---|---|
| 1 | **Monolithe modulaire** : backend FastAPI (Python) + frontend Next.js (TypeScript), monorepo, noyau scientifique `sim-core` indépendant | Un seul backend à déployer ; les frontières entre modules sont imposées par convention et par revue |
| 2 | **File de jobs PostgreSQL** au MVP, sans Redis | Un seul service stateful ; Redis est réexaminé à l'arrivée du temps réel |
| 3 | **Authentification maison** : Argon2id, jeton de session opaque en cookie `HttpOnly`, protection CSRF | Pas de coût par utilisateur, données en UE ; nous portons la responsabilité de cette surface d'attaque (tests et audit dédiés) |
| 4 | **Hébergement sur un cloud européen** (Scaleway ou OVHcloud, choix final avant la mise en production) | Argument de souveraineté ; l'infrastructure reste portable (conteneurs, PostgreSQL standard, API S3) |
| 5 | **Périmètre du MVP** : modèles M1–M5, procédés acycliques, aucune équation saisie par l'utilisateur | Aucun code utilisateur exécuté ; le langage d'équations fera l'objet d'une étude ultérieure |
| 6 | **Développement réalisé par l'agent IA** (Claude Code), validé par le responsable produit | Les livraisons se font par petites étapes vérifiables ; les changements importants sont soumis à validation |

## Alternatives écartées

Elles sont décrites dans [02-architecture-et-technologies.md](../02-architecture-et-technologies.md) : microservices dès le départ, Celery + Redis, Clerk ou Auth0, PaaS hors UE.
