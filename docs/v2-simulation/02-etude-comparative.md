# 02 | Étude comparative : COMSOL, DWSIM, Aspen Plus, outils matériaux

> Livrable 2. Les descriptions des logiciels commerciaux reposent sur leur positionnement public connu ; leurs modules, prix et licences évoluent. Les points marqués **(à vérifier)** doivent être confirmés sur les sites des éditeurs avant toute communication commerciale. Les licences des outils libres ont été vérifiées le 2026-12-21 (sources en fin de document).

## 1. Ce que chaque logiciel fait, et ce que nous en retenons

| Logiciel | Cœur de métier | Approche | Points forts | Limites pour notre cible | Ce que nous reprenons |
|---|---|---|---|---|---|
| **COMSOL Multiphysics** | Multiphysique par éléments finis | Arbre « Model Builder » : géométrie, matériaux, physiques, maillage, étude, résultats ; interface Weak Form PDE | Couplages automatiques, maillage intégré, post-traitement riche, applications compilées | Licence coûteuse par poste et par module ; courbe d'apprentissage ; pas d'assistant qui construit le modèle à partir d'une description | L'arbre du modèle, la logique des sélections (domaines, frontières), les types d'études, la vue « Équations » |
| **Aspen Plus** | Simulation de procédés en régime permanent | Modulaire séquentiel et orienté équations ; bases de propriétés et modèles thermodynamiques très complets | Référence industrielle de la chimie et pétrochimie ; données de propriétés validées | Très coûteux **(à vérifier)** ; centré procédés, pas de champs spatiaux | Concept de flowsheet, courants matière/énergie, paquets de propriétés, analyses de sensibilité |
| **DWSIM** | Simulation de procédés, régime permanent et dynamique | Modulaire séquentiel, compatible CAPE-OPEN | Libre (GPL v3), plus de 400 composés, opérations unitaires nombreuses, analyse de sensibilité et optimisation | .NET, interface de bureau ; licence GPL contraignante en cas de distribution | Bibliothèque d'opérations unitaires comme référence de couverture ; adaptateur optionnel |
| **Materials Studio** (BIOVIA) | Modélisation moléculaire et matériaux | DFT, dynamique moléculaire, mésoscopique | Interface intégrée de la structure à la propriété | Coûteux, réservé aux spécialistes **(à vérifier)** | Le pipeline « structure → calcul → propriété → modèle continu » (multi-échelle, §9.2.2 du cours) |
| **Outils libres** : FEniCSx, scikit-fem, Gmsh, OpenFOAM, LAMMPS, GROMACS, Quantum ESPRESSO, Cantera, IDAES | Moteurs spécialisés | Bibliothèques et codes de calcul, sans interface unifiée | Qualité scientifique, gratuité, transparence | Il faut programmer ; pas de parcours guidé ; pas de traçabilité « produit » | Nous les intégrons comme moteurs derrière des adaptateurs |

## 2. Grille de capacités

✓ couvert ; ◐ partiel ; ✗ absent ; **cible** = notre objectif à la fin de la phase indiquée.

| Capacité | COMSOL | Aspen Plus | DWSIM | Mat. Studio | Python libre | Notre cible |
|---|---|---|---|---|---|---|
| Langage naturel → modèle | ✗ **(à vérifier : des assistants IA apparaissent chez plusieurs éditeurs)** | ✗ (idem) | ✗ | ✗ | ✗ | ✓ MVP (1D, 2D, 3D) ; avancé en phase 3 |
| EDO / cinétique | ✓ | ✓ | ✓ | ◐ | ✓ | ✓ phase 1 |
| Transferts 1D (chaleur, matière) | ✓ | ✗ | ✗ | ✗ | ✓ | ✓ phase 1 |
| Éléments finis 2D/3D | ✓ | ✗ | ✗ | ✗ | ✓ | ✓ MVP (chaleur, diffusion, élasticité, thermomécanique) |
| Couplage multiphysique non linéaire | ✓ | ✗ | ✗ | ✗ | ✓ (FEniCSx) | ◐ MVP (séquentiel), ✓ phase 2b (FEniCSx) |
| CFD | ✓ (module) | ✗ | ◐ | ✗ | ✓ (OpenFOAM) | ◐ phase 4+ |
| Flowsheets, opérations unitaires | ◐ | ✓ | ✓ | ✗ | ◐ (IDAES) | ◐ phase 4 |
| Thermodynamique des mélanges, ELV | ◐ | ✓ | ✓ | ✗ | ✓ (thermo, CoolProp) | ◐ phase 4 |
| Dynamique moléculaire, DFT | ✗ | ✗ | ✗ | ✓ | ✓ (LAMMPS, QE) | ◐ phase 5 |
| Vérification (convergence, solutions de référence) intégrée | ◐ manuel | ✗ | ✗ | ✗ | ◐ manuel | ✓ automatique dès la phase 1 |
| Incertitudes et sensibilité | ◐ (module) | ◐ | ◐ | ✗ | ✓ | ✓ phase 1 |
| Traçabilité (dossier de simulation versionné) | ◐ | ◐ | ✗ | ◐ | ◐ | ✓ phase 1 |
| Accès navigateur, collaboration | ◐ (COMSOL Server) | ◐ **(à vérifier)** | ◐ (DWSIM Pro en ligne) | ✗ | ✗ | ✓ dès la phase 1 |

## 3. Notre positionnement

Nous ne gagnerons pas contre COMSOL ou Aspen Plus sur la profondeur des physiques ou des bases de données avant des années. Le prompt le dit lui-même : ne pas prétendre les égaler sans démonstration.

L'espace libre est ailleurs :

1. **Le chemin du problème au modèle.** Aucun des logiciels de référence ne part d'une description en langage naturel pour poser les hypothèses, demander les données manquantes et construire un modèle vérifiable. C'est notre différenciation principale.
2. **La rigueur rendue visible.** Pré-analyse adimensionnelle, études de convergence, incertitudes et dossier de simulation produits par défaut, pas en option. Les logiciels existants le permettent, mais laissent l'utilisateur le faire.
3. **Le prix d'entrée et l'accès navigateur.** Pour les PME, bureaux d'études et laboratoires, notamment hors Europe et Amérique du Nord, le coût d'une licence commerciale est un frein réel.
4. **La spécialisation métier.** Plasturgie, additifs, emballage, vieillissement : le cours fournit déjà un socle solide sur ces sujets, et c'est le terrain de l'utilisateur.

## 4. Concurrents directs à surveiller (non étudiés en détail)

Les plateformes de simulation en ligne et les assistants IA pour l'ingénierie évoluent vite. Je n'ai pas fait de veille concurrentielle approfondie dans cette étude. **À faire avant la phase de commercialisation** : recenser les offres de simulation dans le navigateur et les assistants IA intégrés aux logiciels existants, avec leurs prix publics.

## 5. Sources vérifiées

- DWSIM, licence GPL v3 : https://github.com/DanWBR/dwsim
- DWSIM Pro, offre commerciale en ligne : https://www.sourceforge.net/p/dwsim/
- COMSOL, types de licence (NSL, CPU, FNL, COMSOL Server) : https://comsol.com/products/licensing
- IDAES, plateforme orientée équations sur Pyomo : https://idaes-pse.readthedocs.io/en/main/explanations/why_idaes.html
