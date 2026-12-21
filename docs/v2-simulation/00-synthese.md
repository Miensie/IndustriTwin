# Matprocess | simulation des matériaux et des procédés assistée par IA | Dossier de conception (phase 0)

> Nouvelle orientation du dépôt ModelingProcessIA (ex-INDUSTRIA TWIN) · 2026-12-21 · **Validé le 2026-12-21 avec un amendement : le MVP va jusqu'à la 3D** (voir [ADR 0003](../adr/0003-pivot-matprocess.md)).
> Sources : prompt maître du projet ; cours « Modélisation et simulation numérique des phénomènes physiques et chimiques dans les matériaux » (102 p.) ; audit du code existant ; licences et prix vérifiés en ligne le 2026-12-21. L'ancien dossier (`docs/00-synthese.md` à `06-…`) reste en place comme historique.

## Sommaire

| # | Livrable | Document |
|---|---|---|
| 1 | Analyse du cours et cartographie des fonctionnalités | [01-analyse-du-cours.md](01-analyse-du-cours.md) |
| 2 | Étude comparative COMSOL, DWSIM, Aspen Plus, outils matériaux | [02-etude-comparative.md](02-etude-comparative.md) |
| 3 | Architecture fonctionnelle | [03-architecture-fonctionnelle.md](03-architecture-fonctionnelle.md) |
| 4 | Architecture technique | [04-architecture-technique.md](04-architecture-technique.md) |
| 5 | Moteurs scientifiques et solveurs par domaine, licences | [05-moteurs-et-solveurs.md](05-moteurs-et-solveurs.md) |
| 6 | Agent IA et ses outils | [06-agent-ia.md](06-agent-ia.md) |
| 7 | Maquettes des écrans | [07-maquettes-ecrans.md](07-maquettes-ecrans.md) |
| 8 | Cahier des charges du MVP | [08-cahier-des-charges-mvp.md](08-cahier-des-charges-mvp.md) |
| 9 | Feuille de route | [09-feuille-de-route.md](09-feuille-de-route.md) |
| 10 | Coûts d'infrastructure et de calcul | [10-couts.md](10-couts.md) |
| 11 | Risques techniques, scientifiques, juridiques, commerciaux | [11-risques.md](11-risques.md) |
| 12 | Commercialisation internationale | [12-commercialisation.md](12-commercialisation.md) |
| | Audit du code existant | [audit-code-existant.md](audit-code-existant.md) |

## L'essentiel en cinq points

1. **Le cours couvre très bien un noyau « matériaux et transferts »** (cinétique, chaleur, diffusion, réaction-diffusion, vérification et incertitudes) et la démarche éléments finis à la COMSOL. Il ne couvre pas la simulation de procédés (flowsheets, thermodynamique des mélanges), la CFD ni les bioprocédés : ces modules demanderont d'autres références.
2. **L'objet central est une spécification de modèle unique (`ModelSpec`)**, JSON validé, versionné, que l'interface graphique, le copilote IA et les moteurs lisent et écrivent. L'IA ne produit jamais de code : elle appelle des outils typés qui modifient la spec, et chaque valeur porte une source obligatoire.
3. **Le MVP réunit un moteur 1D générique vérifié, les éléments finis 2D/3D (Gmsh + scikit-fem) et un premier copilote IA**, validé par six démonstrateurs tirés du cours et du prompt (granulé, migration d'additif, durée de vie d'un PE stabilisé, pièce injectée en 1D puis en 2D dans son moule, contraintes thermiques 3D). Les couplages non linéaires forts et le calcul parallèle (FEniCSx, MPI) suivent juste après le MVP.
4. **Le code existant est sain et largement réutilisable** : comptes, organisations, RLS, audit, file de jobs, worker, traçabilité, rapport PDF, écrans de résultats. Deux petits correctifs, un renommage (`twins` → `studies`), et une isolation par conteneur à prévoir pour la phase 2.
5. **Les licences orientent l'architecture** : moteurs permissifs ou LGPL au cœur (SciPy, scikit-fem, FEniCSx, IDAES, thermo, CoolProp) ; composants GPL (Gmsh, OpenFOAM, LAMMPS, DWSIM) en processus séparés ; OpenModelica (option AGPL) écarté avant analyse juridique.

## Décisions

Validées le 2026-12-21. D1 et D4 ont été tranchées autrement que la proposition initiale ; les autres sont acceptées telles quelles.

| # | Décision proposée | Alternative | Ma recommandation | Décision |
|---|---|---|---|---|
| D1 | Pivoter dans ce dépôt en gardant le socle (déjà choisi) ; **choisir un nom de produit** (INDUSTRIA TWIN ne correspond plus) | Garder le nom | Nouveau nom ; à toi de le proposer | **Matprocess**, sous-titre « simulation des matériaux et des procédés assistée par IA » ; disponibilité du domaine et des marques à vérifier |
| D2 | `ModelSpec` comme objet central, l'IA n'agit que par outils typés | IA qui génère du code Python exécuté en bac à sable | `ModelSpec` (exigence du prompt, plus sûr, plus traçable) | Acceptée |
| D3 | **Copilote IA v1 (1D) dans le MVP**, alors que le prompt le place en phase 3 | Respecter l'ordre du prompt | Copilote dès le MVP : c'est la différenciation | Acceptée ; le copilote couvre aussi la 2D/3D du MVP |
| D4 | MVP limité au 1D (chapitres 4 à 7, 10, 11 du cours) | MVP avec éléments finis 2D | 1D d'abord : plus rapide, entièrement vérifiable, couvre les cas métier | **MVP jusqu'à la 3D** : 1D + éléments finis 2D/3D (chaleur, diffusion, élasticité, thermomécanique) ; FEniCSx après le MVP |
| D5 | Procédés sur IDAES + thermo/CoolProp, DWSIM en option | DWSIM comme moteur principal | IDAES (licence BSD, Python, orienté équations) | Acceptée |
| D6 | Garder la file PostgreSQL ; SSE ; un conteneur par run ; pas de Kubernetes avant la phase 3 | Redis/Celery, Kubernetes dès le départ | Rester simple tant que la charge ne l'exige pas | Acceptée ; conteneur par run obligatoire dès le MVP |
| D7 | Facturation : crédits en vCPU-heure + quota d'études IA ; prix à tester | Abonnement seul | Crédits + quota : le coût IA domine au début | Acceptée |
| D8 | Hébergement européen (ADR 0001), prix revus en hausse en 2026 | Autre fournisseur | Garder l'Europe, comparer 2 ou 3 fournisseurs avant de commander | Acceptée |

## Prochaines étapes

1. [ADR 0003](../adr/0003-pivot-matprocess.md) : le pivot et les décisions D1 à D8 (fait).
2. Tranche 1.0 : correctifs de l'audit, renommage, schéma `ModelSpec` v1.
3. Tranche 1.2 : moteur 1D chaleur, avec D1 comme premier démonstrateur vérifié.

## Limites de cette étude

- Les pages 58 et 100 du cours (presque uniquement des figures) n'ont pas été examinées visuellement.
- Les capacités et prix des logiciels commerciaux viennent de leur positionnement public, non d'un essai ; les points marqués « à vérifier » doivent l'être avant toute communication.
- Les durées et coûts sont des estimations ; aucune mesure de performance n'a été faite.
- Pas de veille concurrentielle approfondie sur les nouveaux outils de simulation assistée par IA.
- Les questions de licences et de responsabilité demandent un avis juridique.
