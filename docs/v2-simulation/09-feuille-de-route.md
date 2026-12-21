# 09 | Feuille de route de développement

> Livrable 9. Les durées sont des **estimations de ma part** pour un développement mené par une personne assistée d'un agent IA, au rythme observé sur INDUSTRIA TWIN (phases 0 à 3 et M2 réalisées en peu de jours, mais sur un périmètre bien plus simple). Elles serviront de repère, pas d'engagement. Chaque tranche se termine par une démonstration réellement exécutée.

## 1. Vue d'ensemble

Depuis l'ADR 0003, le MVP couvre la phase 1 du prompt et la partie linéaire de la phase 2 (jusqu'à la 3D).

| Phase | Contenu | Durée estimée | Condition pour passer à la suivante |
|---|---|---|---|
| **0** Analyse et conception | Cette étude ; décisions D1 à D8 | terminée le 2026-12-21 | |
| **MVP** (phase 1 + phase 2 linéaire) | Moteur 1D, éléments finis 2D/3D (Gmsh, scikit-fem), visualisation de champs, copilote IA, isolation des runs | **8 à 12 mois** | D1–D6 acceptés ; 5 à 10 testeurs externes ont construit une étude seuls, dont une en 3D |
| **2b** Multiphysique avancée | FEniCSx, PETSc, MPI ; couplages non linéaires forts (cuisson d'une pièce épaisse, §13.5) ; viscoélasticité ; grands modèles | 3 à 4 mois | Moule (§13.3) et patte (§13.4) en P2 concordant avec scikit-fem ; premiers clients payants |
| **3** AI Copilot avancé | Diagnostics de convergence, optimisation (cycle de cuisson, exercice 11), géométrie complexe en langage naturel | 3 à 4 mois | Banc d'essai élargi ; taux de specs valides mesuré |
| **4** Process Simulation | IDAES + thermo/CoolProp ; flowsheets, réacteurs, échangeurs, distillation simple | 6 mois et plus | Cas publiés reproduits ; besoin client confirmé |
| **5** Advanced Materials | LAMMPS, ASE, Quantum ESPRESSO ; pipeline multi-échelle | selon demande | Clients identifiés |
| **6** Industrial Digital Twin | OPC UA, MQTT en lecture seule, calibration continue, dérives | selon demande | Reprend la vision INDUSTRIA TWIN sur un socle solide |

## 2. MVP détaillé

| Tranche | Contenu | Estimation | Démonstration de fin de tranche |
|---|---|---|---|
| **1.0** Remise à niveau | Correctifs de l'audit (points 1 et 2) ; renommage `twins` → `studies` ; schéma `ModelSpec` v1 | 1 à 2 semaines | Les tests existants passent après la migration ; les modèles M1–M3 tournent depuis une `ModelSpec` |
| **1.1** Unités, expressions, sources | Grammaire d'expressions sûre + analyse dimensionnelle ; paramètres sourcés ; statut de confiance | 2 semaines | Une expression fausse est refusée ; un paramètre illustratif bloque le statut |
| **1.2** Moteur 1D : chaleur | Plan, cylindre, sphère ; Dirichlet, Neumann, Robin ; propriétés f(T) ; événements ; étude de convergence | 2 à 3 semaines | D1 exact contre la série analytique, ordre 2 observé |
| **1.3** Moteur 1D : matière et couplages | Fick, D(C), partage, multicouche, perte en surface, réaction-diffusion | 3 semaines | D2 et D3 contre les références du cours |
| **1.4** Cinétique | Bibliothèque, réseaux de réactions, Kamal-Sourour, radicalaire ; balayages | 2 semaines | Kissinger retrouve Ea ; A → B → C analytique |
| **1.5** Données et incertitudes | Import CSV/XLSX ; calibration ; Arrhenius ; Monte Carlo ; sensibilité | 2 à 3 semaines | §10.4 et §10.5 reproduits |
| **1.6** Isolation et files de calcul | Conteneur par run, files par moteur, plusieurs workers, stockage objet des artefacts (audit point 3) | 2 à 3 semaines | Run sans réseau ; dépassement arrêté proprement ; un run long ne bloque pas les runs 1D |
| **1.7** Géométrie et maillage | Gmsh en conteneur : primitives, booléens, fragmentation, import STEP, sélections nommées, maillage | 3 à 4 semaines | Géométrie du moule (§12.3) et de la patte (§12.4) construites depuis une `ModelSpec` |
| **1.8** Éléments finis | scikit-fem : chaleur, diffusion, élasticité, thermomécanique ; suite de vérification | 4 à 6 semaines | Barre (§8.2), plaque trouée (§8.3), solution manufacturée 2D ; D5 et D6 calculés |
| **1.9** Interface | Arbre du modèle, panneau propriétés, visualisation 1D, visualisation de champs 2D/3D (vtk.js), matériaux, i18n FR/EN | 6 à 8 semaines | Construire D1 et D5 entièrement à la main dans l'interface |
| **1.10** Copilote v1 | Passerelle LLM, orchestrateur, outils (dont géométrie), journal d'actions, banc d'essai | 4 à 6 semaines | D1–D6 construits depuis une description ; zéro valeur sans source sur le banc |
| **1.11** Mise en service | Crédits, dossier de simulation, déploiement, documentation | 2 à 3 semaines | Un testeur externe réalise D5 seul et télécharge son dossier |

La somme des tranches donne environ 33 à 45 semaines, soit 8 à 11 mois. Si tu veux montrer quelque chose plus tôt, une **version intermédiaire** est possible après la tranche 1.5 (moteur 1D complet, interface minimale) pour recueillir des retours, sans attendre la 3D.

## 3. Pratiques de développement (toutes phases)

- Une tranche = une branche, des tests unitaires, des tests scientifiques, des tests d'intégration, une démonstration exécutée.
- Le prompt l'exige et je le maintiens : aucun bouton fictif, aucun résultat simulé artificiellement ; une fonctionnalité non branchée sur un moteur réel n'apparaît pas, ou porte la mention « expérimental ».
- Chaque décision structurante donne un ADR dans `docs/adr/`.
- CI identique à l'existant (ruff, mypy, pytest, audit des dépendances, lint, build, e2e), plus un job « suite de vérification scientifique » par image de moteur.
