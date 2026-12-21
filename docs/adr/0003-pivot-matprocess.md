# ADR 0003 | Pivot vers Matprocess

- **Statut :** acceptée
- **Date :** 2026-12-21
- **Décideur :** responsable produit, sur la base du dossier [v2-simulation/00-synthese.md](../v2-simulation/00-synthese.md)
- **Remplace :** la décision 5 de l'ADR 0001 (périmètre du MVP limité aux modèles M1 à M5). Les décisions 1, 2, 3, 4 et 6 de l'ADR 0001 restent valables.

## Contexte

Le projet INDUSTRIA TWIN (jumeaux numériques industriels) est réorienté vers une plateforme SaaS de modélisation et de simulation scientifique assistée par IA, inspirée de COMSOL, DWSIM, Aspen Plus et des outils de simulation des matériaux. Le socle existant (comptes, organisations, RLS, audit, file de jobs, worker, `sim-core`, écrans de résultats, rapport PDF) est conservé.

## Décisions

| # | Décision | Conséquence principale |
|---|---|---|
| D1 | Le produit s'appelle **Matprocess**, sous-titre « simulation des matériaux et des procédés assistée par IA ». Le dépôt reste `ModelingProcessIA` | Disponibilité du domaine et des marques à vérifier avant toute communication publique |
| D2 | Une **spécification de modèle unique (`ModelSpec`)**, JSON validé et versionné, est lue et écrite par l'interface, l'IA et les moteurs. L'IA n'agit que par des outils typés, jamais en générant du code exécuté. Chaque valeur porte une source | `twins` et `twin_versions` deviennent `studies` et `study_versions` (migration 0003) ; la ModelSpec y sera stockée à partir de la tranche 1.1 |
| D3 | Un **copilote IA v1** fait partie du MVP (le prompt le plaçait en phase 3) | Banc d'essai de l'agent dès le MVP ; coût IA suivi par étude |
| D4 | Le **MVP va jusqu'à la 3D** : moteur 1D générique, géométrie et maillage Gmsh, éléments finis scikit-fem (chaleur, diffusion, élasticité linéaire, thermomécanique séquentielle), visualisation de champs 2D/3D | MVP estimé à 8 à 11 mois au lieu de 4 à 6 ; FEniCSx, MPI et couplages non linéaires forts arrivent en phase 2b, juste après le MVP |
| D5 | Les procédés s'appuieront sur IDAES + thermo/CoolProp ; DWSIM reste un adaptateur optionnel | Pile Python homogène, licences permissives |
| D6 | File de jobs PostgreSQL conservée ; SSE pour le temps réel ; **un conteneur isolé par run dès le MVP** ; pas de Kubernetes avant la phase 3 | Le worker actuel (processus enfant, 60 s, 1 Gio) est remplacé dans la tranche 1.6 |
| D7 | Facturation par crédits (vCPU-heure) + quota d'études assistées par l'IA ; montants à tester | Estimation du coût affichée avant chaque run |
| D8 | Hébergement européen maintenu ; comparer 2 ou 3 fournisseurs avant de commander, les prix ayant fortement augmenté en 2026 | |

## Alternatives écartées

Décrites dans le dossier `v2-simulation` : IA générant du code exécuté en bac à sable (D2), MVP limité au 1D (D4), DWSIM comme moteur principal (D5), Redis/Celery et Kubernetes dès le départ (D6).
