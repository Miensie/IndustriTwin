# 03 | Architecture fonctionnelle

> Livrable 3. Décrit ce que fait le produit, module par module, et l'objet central qui les relie : la **spécification de modèle**.

## 1. L'idée structurante : une spécification de modèle unique

Tous les modules lisent et écrivent le même objet : la **spécification de modèle** (`ModelSpec`), un document JSON validé par schéma (Pydantic côté serveur). Elle reprend les nœuds de l'arbre COMSOL et les étapes du §1.1 du cours.

```
ModelSpec (version immuable, empreinte SHA-256)
├── problème        : objectif, grandeurs recherchées, critères (ex. « T cœur < 80 °C »)
├── hypothèses      : liste, chacune avec statut (proposée par l'IA | validée | rejetée) et justification
├── paramètres      : nom, valeur, unité, incertitude, source (mesure | base | hypothèse | illustratif)
├── géométrie       : 1D (plan | cylindre | sphère, couches) ; 2D/3D (primitives, booléens, import CAO)
├── sélections      : domaines et frontières nommés
├── matériaux       : affectation domaine → matériau (version de la fiche matériau)
├── physiques       : liste de physiques (chaleur, diffusion, réaction, élasticité…), termes, couplages
├── conditions      : initiales ; aux limites (Dirichlet, Neumann, Robin, partage, continuité)
├── maillage        : taille, raffinements, ordre des éléments
├── études          : stationnaire | temporelle | paramétrique | convergence | incertitudes | optimisation
├── solveur         : moteur, méthode, tolérances (choisis automatiquement, modifiables)
└── sorties         : sondes, coupes, grandeurs dérivées, événements (« temps pour atteindre… »)
```

Pourquoi c'est la bonne décision :

- **L'IA ne produit jamais de code.** Elle produit ou modifie une `ModelSpec` par des outils structurés. Le schéma refuse ce qui est incomplet, incohérent ou dimensionnellement faux. C'est l'exigence du prompt (« ne jamais exécuter du code arbitraire produit par le modèle »).
- **Le mode graphique et le mode conversationnel éditent le même objet.** Passer de l'un à l'autre à tout moment devient trivial.
- **Les moteurs sont interchangeables.** Un adaptateur traduit la `ModelSpec` vers scikit-fem, FEniCSx ou le moteur 1D. La même spécification peut être résolue par deux moteurs pour une vérification croisée (§13.3 du cours).
- **La reproductibilité est native.** Une spécification versionnée + la version du moteur + l'empreinte = un résultat reproductible.

Le code existant contient déjà l'embryon de cette idée : `sim_core.contract.Model` (paramètres typés avec unités, bornes physiques, domaine de validité, hypothèses, limites, références) et les versions immuables de jumeaux. La `ModelSpec` généralise ce contrat : on passe d'une **bibliothèque de modèles figés** à des **physiques composables sur une géométrie**.

## 2. Les dix modules

Pour chaque module : utilité, complexité, moteur, données requises, méthodes numériques, validation, dépendances. Le détail fonction par fonction pour le MVP est au livrable 8.

| # | Module | Utilité | Complexité | Moteur | Données requises | Méthodes | Validation | Dépend de |
|---|---|---|---|---|---|---|---|---|
| 1 | **AI Modeling Studio** | Transformer une description en `ModelSpec` ; poser les questions manquantes | É | LLM via couche d'abstraction + outils structurés | Description, réponses, documents joints | Extraction structurée, planification, appels d'outils | Banc de scénarios (exercices du cours), taux de spec valides | 3, 4, 5, 9 |
| 2 | **Geometry Studio** | Créer et sélectionner domaines et frontières | 1D : F ; 2D/3D : É | 1D interne ; Gmsh (noyau OpenCASCADE) | Dimensions, fichiers STEP | Constructive solid geometry, fragmentation pour interfaces conformes | Volumes et aires calculés contre valeurs analytiques | 5 |
| 3 | **Material Properties Database** | Propriétés sourcées, versionnées, avec domaine de validité | M (logiciel), É (contenu) | PostgreSQL + `pint` | Fiches fournisseurs, littérature, mesures utilisateur | Interpolation de tables, lois T-dépendantes (Arrhenius, WLF) | Toute valeur a une source ; contrôles d'unités et de plages | 10 |
| 4 | **Physics Studio** | Choisir et coupler les physiques, définir CI/CL, sources | M | Catalogue de physiques (formes fortes 1D, formes faibles 2D/3D) | Paramètres de la physique | Bilans de conservation (§1.3 du cours), formes faibles (§12.2) | Solutions manufacturées par physique | 3, 5 |
| 5 | **Simulation Engine** | Résoudre | É à TÉ | Moteur 1D (SciPy), scikit-fem, FEniCSx/PETSc, puis IDAES, LAMMPS… | `ModelSpec` | Méthode des lignes + BDF ; éléments finis ; Newton ; MPI | Suite de vérification du livrable 1 §4 | Infra de calcul |
| 6 | **Process Simulation Studio** | Flowsheets, bilans, opérations unitaires | TÉ | IDAES/Pyomo + thermo/CoolProp ; adaptateur DWSIM optionnel | Composés, paquets thermodynamiques, cinétiques | Équations algébriques et DAE, flash, optimisation non linéaire | Cas publiés (à identifier), fermeture des bilans | 3, 5 |
| 7 | **Results & Visualization Studio** | Courbes, champs, coupes, animations, comparaison, export | M (2D), É (3D) | ECharts (déjà en place), vtk.js ou Three.js, PyVista côté serveur | Résultats du moteur | Interpolation, extraction de coupes, isosurfaces | Valeurs affichées = valeurs du moteur (tests) | 5 |
| 8 | **Optimization & DoE** | Balayages, sensibilité, optimisation sous contraintes, plans d'expériences | M à É | SciPy (`optimize`, `stats.qmc`), éventuellement Pyomo ; SALib **(licence à vérifier)** | Variables, bornes, objectifs, contraintes | Monte Carlo, Sobol/Morris, Nelder-Mead, SLSQP, substituts | Problèmes tests à optimum connu | 5 |
| 9 | **AI Engineering Copilot** | Expliquer, diagnostiquer, comparer, interpréter, rédiger le rapport | É | Agents spécialisés (livrable 6) | Spec, diagnostics, résultats | Règles G1 à G13 du livrable 1, raisonnement du LLM encadré | Revue humaine sur échantillon, banc de diagnostics | 1, 5, 7 |
| 10 | **Project & Collaboration** | Projets, versions, partage, rôles, rapports, reproductibilité | M | **Déjà opérationnel en grande partie** (comptes, organisations, rôles, RLS, audit, versions, PDF) | | | Tests d'isolation multi-tenant existants | |

## 3. Arbre du modèle (inspiré du Model Builder)

```
Projet
└── Étude « Refroidissement pièce PE »                (une ModelSpec, versionnée)
    ├── 0. Problème et hypothèses                      ← l'IA propose, l'ingénieur valide
    ├── 1. Paramètres globaux
    ├── 2. Géométrie
    │    ├── Domaines : pièce, moule
    │    └── Frontières : canaux, faces extérieures, interface
    ├── 3. Matériaux       pièce → PE-HD v3 ; moule → acier 1.2311 v1
    ├── 4. Physiques
    │    ├── Transfert de chaleur (solides)
    │    │    ├── Valeur initiale
    │    │    ├── Convection : canaux (h, T eau)
    │    │    └── Convection : extérieur (h air)
    │    └── Couplages
    ├── 5. Maillage        taille, raffinement à l'interface
    ├── 6. Études
    │    ├── Temporelle 0 à 60 s
    │    ├── Paramétrique T eau ∈ {20, 40, 60} °C
    │    └── Convergence (maillage ×2, pas ×2)
    ├── 7. Résultats       sondes, coupes, cartes, animation
    └── 8. Dossier de simulation (rapport)
```

Chaque nœud a deux faces : un formulaire (mode graphique) et une représentation conversationnelle (« change h dans les canaux à 2 000 W/m²/K »). Les deux modifient la même `ModelSpec`.

## 4. Parcours utilisateur

Les 15 étapes du prompt, regroupées en cinq temps. Chaque étape reste modifiable à la main.

| Temps | Étapes du prompt | Ce qui se passe | Qui décide |
|---|---|---|---|
| **Poser** | 1–4 | Création du projet ; description libre ; l'IA identifie phénomènes, variables, données manquantes ; propose des hypothèses ; **pré-analyse adimensionnelle** | L'ingénieur valide chaque hypothèse (bouton explicite, tracé dans l'audit) |
| **Construire** | 5–9 | Géométrie, matériaux, physiques, conditions, maillage ; chaque valeur manquante est demandée ou marquée « hypothèse » avec sa justification | L'ingénieur ; l'IA ne remplit jamais silencieusement |
| **Résoudre** | 10–11 | Choix automatique du moteur et du solveur (modifiable) ; estimation du coût en crédits avant lancement ; exécution isolée | L'ingénieur lance |
| **Comprendre** | 12–13 | Résultats interactifs ; diagnostics numériques ; interprétation par l'IA avec limites explicites | L'IA propose, l'ingénieur juge |
| **Exploiter** | 14–15 | Scénarios, balayages, optimisation, comparaison ; dossier de simulation exporté | L'ingénieur |

## 5. Statuts de confiance d'un résultat

Pour respecter l'interdiction de « présenter une simulation non validée comme une prédiction industrielle certaine », chaque run porte un statut visible partout (écran, export, rapport) :

| Statut | Condition | Libellé affiché |
|---|---|---|
| Exploratoire | Au moins un paramètre illustratif ou une hypothèse non validée | « Exploratoire : paramètres non confirmés » |
| Vérifié numériquement | Convergence maillage et pas de temps démontrée, moteur dans sa suite de vérification | « Résolution vérifiée » |
| Calibré | Paramètres ajustés sur des mesures | « Calibré sur [jeu de données] » |
| Validé | Comparé à des mesures indépendantes, écart quantifié | « Validé contre [jeu de données], écart [x] » |

Un résultat ne peut pas être « validé » sans être « vérifié ». Le statut ne peut pas être monté manuellement sans la preuve correspondante.
