# 05 | Moteurs scientifiques et solveurs par domaine

> Livrable 5. Principe du prompt : ne pas écrire un solveur maison quand un moteur éprouvé existe. Exception assumée : le moteur 1D (méthode des lignes sur SciPy), parce qu'il est court, entièrement couvert par les solutions de référence du cours et qu'il évite une dépendance lourde pour les cas les plus fréquents.

## 1. Moteur recommandé par domaine

| Domaine | Moteur principal | Méthodes | Moteur de vérification croisée | Phase |
|---|---|---|---|---|
| Cinétique (EDO, réseaux de réactions) | SciPy `solve_ivp` (existant) | RK45 / BDF / Radau / LSODA, événements | Solutions analytiques (§4.3 du cours) | 1 |
| Cinétique détaillée en phase gaz | Cantera | Réacteurs 0D, équilibre | | 4 |
| Chaleur, diffusion, réaction-diffusion 1D | **Moteur 1D interne** (SciPy, `scipy.sparse`) | Méthode des lignes, volumes finis, BDF + jacobienne creuse | Séries analytiques ; scikit-fem 1D | 1 |
| Calibration, identification | SciPy (`curve_fit`, `least_squares`, `nnls`) | Moindres carrés, covariance | Données synthétiques à paramètres connus | 1 |
| Incertitudes, sensibilité | NumPy (tirages), SciPy (`stats.qmc`, rangs de Spearman) ; SALib pour Sobol **(licence à vérifier)** | Monte Carlo, hypercube latin, Sobol, Morris | Fonctions tests à indices connus | 1 |
| Géométrie et maillage | Gmsh (OpenCASCADE) | CSG, fragmentation, champs de taille, groupes physiques | Mesures géométriques analytiques | MVP |
| Éléments finis 2D/3D légers | **scikit-fem** | Formes faibles, P1/P2, `splu`, Euler implicite | Solutions de référence du cours ; FEniCSx dès la phase 2b | MVP |
| Éléments finis grands modèles, non linéaire, parallèle | **FEniCSx** (DOLFINx, UFL, Basix, FFCx) + PETSc | Newton (SNES), CG + AMG, GMRES + hypre, MPI | scikit-fem | 2b |
| Post-traitement et export | meshio, PyVista (serveur), vtk.js (client) | VTU, XDMF | | MVP |
| Mécanique des fluides | OpenFOAM (processus séparé) | Volumes finis | Cas de référence OpenFOAM | 4+ |
| Procédés, flowsheets, optimisation | **IDAES** sur Pyomo, solveur IPOPT | Orienté équations, DAE, optimisation non linéaire | Bilans fermés, cas publiés | 4 |
| Propriétés thermodynamiques | **thermo** (ChEDL), **CoolProp** | Équations d'état cubiques, coefficients d'activité, Helmholtz | Valeurs tabulées de référence | 4 |
| Procédés (option) | DWSIM via son interface d'automatisation | Modulaire séquentiel | IDAES | 4 (option) |
| Systèmes dynamiques Modelica | OpenModelica / FMU | DAE | | 6 (à réévaluer, voir licences) |
| Dynamique moléculaire | LAMMPS (processus séparé), ASE | Verlet, thermostats | Fluide LJ du cours (§9.2) | 5 |
| DFT | Quantum ESPRESSO via ASE | Ondes planes | | 5 |

## 2. Licences : ce qui compte pour un SaaS commercial

Je ne suis pas juriste : ce tableau sert à orienter l'architecture, pas à remplacer un avis juridique. **Une revue par un avocat spécialisé en licences logicielles est nécessaire avant la commercialisation et avant toute offre de déploiement privé.**

Règle générale à retenir :

- **Licences permissives** (BSD, MIT) : intégration libre, y compris en déploiement privé chez le client. Garder les mentions de copyright.
- **LGPL** : utilisable comme bibliothèque liée dynamiquement ; les modifications de la bibliothèque elle-même doivent être publiées si on la distribue.
- **GPL** : en SaaS pur, le logiciel tourne sur nos serveurs sans être distribué ; l'obligation de fournir le source est généralement liée à la distribution. **Mais un déploiement privé chez un client est une distribution.** Il faut donc garder les composants GPL dans des processus séparés (appel par fichiers ou ligne de commande, pas d'édition de liens avec notre code) et être prêt à fournir leur source.
- **AGPL** : l'obligation s'étend aux utilisateurs qui interagissent avec le logiciel par le réseau. À éviter dans le cœur du SaaS, ou à isoler avec beaucoup de prudence.

| Composant | Licence | Vérifiée | Conséquence pour nous |
|---|---|---|---|
| NumPy, SciPy | BSD-3 | connue, non revérifiée ici | Aucune contrainte |
| SymPy | BSD | **à vérifier** | Aucune contrainte attendue |
| scikit-fem | BSD-3-Clause | ✓ | Aucune contrainte |
| DOLFINx (FEniCSx) | LGPL-3.0 ou ultérieure | ✓ | Utiliser sans modifier, dans l'image `engine-fenicsx` ; publier nos éventuels correctifs |
| PETSc | BSD-2 | **à vérifier** | Aucune contrainte attendue |
| Gmsh | GPL-2.0 ou ultérieure, avec exception Gmsh | ✓ | Processus séparé dans le conteneur de maillage ; une licence commerciale de Gmsh existe **(conditions à vérifier)** si le déploiement privé l'exige |
| meshio, PyVista | MIT | **à vérifier** | Aucune contrainte attendue |
| OpenFOAM | GPL-3.0 | ✓ | Processus séparé ; source fournie en déploiement privé |
| Cantera | BSD-3-Clause | ✓ | Aucune contrainte |
| thermo (ChEDL) | MIT | ✓ | Aucune contrainte |
| CoolProp | MIT | ✓ | Aucune contrainte |
| IDAES | BSD-3-Clause | ✓ | Aucune contrainte ; vérifier la licence du solveur IPOPT et de ses solveurs linéaires (HSL notamment) **(à vérifier)** |
| Pyomo | BSD | **à vérifier** | Aucune contrainte attendue |
| DWSIM | GPL-3.0 | ✓ | Processus séparé, et .NET : adaptateur optionnel seulement |
| OpenModelica | OSMC-PL, dont une option AGPL-3.0 pour tout le monde | ✓ | **Risque AGPL en SaaS** ; adhésion à l'OSMC pour d'autres conditions, ou s'en tenir à l'import de FMU **(à étudier en phase 6)** |
| LAMMPS | GPL-2.0 (une version LGPL existe aussi) | ✓ | Processus séparé |
| Quantum ESPRESSO | GPL-2.0 | ✓ | Processus séparé |
| ASE, GROMACS | LGPL-2.1 | **à vérifier** | Probablement compatible |

## 3. Adaptateurs : un contrat commun

Chaque moteur est caché derrière un adaptateur qui implémente le même contrat :

```python
class EngineAdapter(Protocol):
    name: str                      # ex. "fem-skfem"
    version: str                   # version du moteur ET de l'adaptateur
    def supports(self, spec: ModelSpec) -> Support: ...       # oui / non, avec raison
    def estimate(self, spec: ModelSpec) -> ResourceEstimate: ...  # nb d'inconnues, RAM, durée
    def run(self, spec: ModelSpec, workdir: Path, progress: Callable) -> RunOutput: ...
```

- `supports` permet à l'agent de sélection des solveurs de choisir, et d'expliquer pourquoi un moteur ne convient pas.
- `estimate` alimente l'affichage du coût avant lancement (crédits).
- `run` s'exécute dans le conteneur isolé ; il ne reçoit que la `ModelSpec` et un dossier de travail.

Ce contrat est l'unique point d'extension : ajouter un moteur ne touche ni l'API, ni l'interface, ni l'agent.

## 4. Ce que je déconseille

- **Écrire un solveur éléments finis maison** : scikit-fem et FEniCSx couvrent le besoin, avec des années de tests.
- **Embarquer DWSIM comme moteur principal** : pile .NET, interface de bureau, GPL ; IDAES + thermo est plus cohérent avec le reste de la plateforme.
- **Intégrer OpenModelica dans le SaaS avant une analyse juridique** : option AGPL.
- **Lancer la DFT et la dynamique moléculaire avant d'avoir des clients qui les paient** : coûts de calcul élevés, public spécialisé, concurrence d'outils établis.

## 5. Sources des licences vérifiées

- DOLFINx : https://github.com/FEniCS/dolfinx
- scikit-fem : https://github.com/kinnala/scikit-fem
- Gmsh (paquet Debian) : https://metadata.ftp-master.debian.org/changelogs/main/g/gmsh/stable_copyright
- OpenFOAM : https://openfoam.org/
- DWSIM : https://github.com/DanWBR/dwsim
- OpenModelica (OSMC-PL) : https://openmodelica.org/osmc-pl/osmc-pl-1.8-header.txt
- LAMMPS : https://docs.lammps.org/Intro_opensource.html
- Quantum ESPRESSO (paquet Debian) : https://sources.debian.org/copyright/license/espresso/6.7-2
- Cantera : https://freshports.org/science/cantera
- thermo : https://github.com/conda-forge/thermo-feedstock
- CoolProp : https://anaconda.org/cf-post-staging/coolprop
- IDAES : https://edx.netl.doe.gov/dataset/idaes-pse-2-1-0-release
