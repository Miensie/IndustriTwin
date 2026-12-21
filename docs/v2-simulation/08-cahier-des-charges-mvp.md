# 08 | Cahier des charges du MVP

> Livrable 8. **Périmètre validé le 2026-12-21 (ADR 0003)** : le MVP réunit la **phase 1 du prompt (Scientific Modeling Core)**, la partie linéaire de la **phase 2 (Multiphysics Studio, jusqu'à la 3D)** et une **première version du copilote IA** (décision D3). Les couplages non linéaires forts, le calcul parallèle MPI et FEniCSx suivent juste après le MVP.

## 1. Objectif du MVP

Un ingénieur décrit un problème de transfert de chaleur, de diffusion, de cinétique ou de contraintes thermiques dans une pièce ou un matériau ; la plateforme l'aide à le poser, le résout en 1D quand c'est possible ou sur une géométrie 2D/3D par éléments finis, avec des moteurs vérifiés, quantifie l'incertitude, et produit un dossier de simulation traçable. Tout résultat affiche honnêtement son statut de confiance.

## 2. Démonstrateurs (critères d'acceptation globaux)

Le MVP est accepté quand ces six études se construisent **depuis une description en langage naturel**, s'exécutent, et retrouvent les solutions de référence du cours :

| # | Démonstrateur | Référence du cours | Ce qu'il prouve |
|---|---|---|---|
| D1 | Refroidissement d'un granulé de PE dans l'eau ; temps pour que le cœur passe sous 60 °C ; incertitude sur h | §5.4, §10.4, §10.5 | Chaleur 1D sphérique, Robin, événement, Monte Carlo, calibration |
| D2 | Migration d'un additif d'un film vers un liquide (coefficient de partage) | §6.2, §6.2.1 | Diffusion, condition d'interface, bilan de masse |
| D3 | Durée de vie d'un PE stabilisé : film 50 µm contre plaque 2 mm, comparée à l'extrapolation d'Arrhenius | §11 | Réaction-diffusion, Arrhenius sur 3 paramètres, garde-fou G5 |
| D4 | Pièce injectée refroidie dans un moule, **réduite en 1D dans l'épaisseur** | Cas du prompt, §12.3 | L'IA propose la réduction de dimension (G13) avec son hypothèse |
| D5 | Même pièce **en 2D dans son moule** avec canaux de refroidissement ; temps pour que le cœur atteigne 80 °C ; balayage de la température de l'eau | Cas du prompt, §12.3 | Géométrie par opérations booléennes, interface conforme, éléments finis transitoires, sondes, coupes ; écart avec D4 expliqué |
| D6 | Contraintes thermiques **3D** dans une patte en aluminium chauffée par un axe | §12.4 | Chaleur stationnaire puis élasticité avec dilatation thermique ; résultats 3D (coupes, isosurfaces, déformée) ; avertissement de singularité (G10) |

## 3. Fonctionnalités

Complexité : F faible, M moyenne, É élevée.

| # | Fonctionnalité | Utilité | Cpx | Moteur | Données requises | Méthodes numériques | Critères de validation | Dépendances |
|---|---|---|---|---|---|---|---|---|
| F1 | Études et `ModelSpec` versionnées (migration depuis `twins`) | Base de tout : un objet unique, immuable par version | M | API + PostgreSQL | | | Migration sans perte des données existantes ; versions immuables (test existant à adapter) | Existant |
| F2 | Unités et expressions sûres | Éviter la première cause d'erreur (§2 du cours) | M | `pint`, `ast` en liste blanche (sans SymPy) | | Analyse dimensionnelle symbolique | Une expression dimensionnellement fausse est refusée avec un message clair ; aucune exécution de code arbitraire (tests d'attaque) | F1 |
| F3 | Paramètres sourcés et statut de confiance | Ne jamais présenter un résultat non validé comme certain | M | API | Source de chaque valeur | | Un run avec une valeur illustrative ne peut pas dépasser « exploratoire » | F1 |
| F4 | Pré-analyse adimensionnelle | Choisir la bonne physique avant de calculer (G1) | F | `engine-core` | Dimensions, propriétés | Bi, Fo, Da, Pe, Thiele, temps caractéristiques | Valeurs identiques au calcul manuel sur D1–D4 | F2 |
| F5 | Bibliothèque cinétique | Cinétiques de vieillissement, réticulation, polymérisation | M | `engine-core` (`solve_ivp`) | A, Ea, ordres, stœchiométrie | Ordre n, Arrhenius, réseaux de réactions, Kamal-Sourour, radicalaire (complet et AEQS), BDF | A → B → C analytique (§4.3) ; Robertson (§3.4) ; AEQS proche du complet (§4.5) | F2 |
| F6 | Moteur 1D générique | Chaleur, diffusion, réaction-diffusion | É | `engine-core` (nouveau) | Géométrie 1D, couches, propriétés (constantes ou f(T, C)), CI, CL | Méthode des lignes, volumes finis conservatifs, plan/cylindre/sphère, Dirichlet/Neumann/Robin, partage, perte en surface, multicouche, BDF + `jac_sparsity` | Toutes les lignes 1D de la suite du livrable 1 §4, avec l'ordre de convergence attendu | F2, F5 |
| F7 | Études | Répondre à la question posée | M | `engine-core` | | Temporelle, stationnaire, balayage paramétrique, événements (« temps pour atteindre ») | Temps-seuil identique à `brentq` sur la solution analytique (D1) | F6 |
| F8 | Vérification automatique | Rendre la rigueur visible (G9) | M | `engine-core` | | Deux ou trois résolutions, ordre observé, extrapolation de Richardson | L'ordre observé est affiché ; une erreur de discrétisation volontaire le dégrade (test) | F6 |
| F9 | Incertitudes et sensibilité | Savoir où porter l'effort de mesure (§10.4) | M | `engine-core` | Lois de probabilité des paramètres | Monte Carlo, hypercube latin, corrélations de rang de Spearman | Retrouve la hiérarchie de sensibilité du §10.4 (h dominant) | F7 |
| F10 | Données, calibration, identification | Ajuster un modèle à des mesures (§4.2, §4.4, §6.3, §10.5) | M | `engine-core` (SciPy) | Fichiers CSV/XLSX importés | `curve_fit` / `least_squares`, covariance, régression d'Arrhenius, Kissinger | Retrouve des paramètres connus sur données synthétiques ; matrice de corrélation affichée ; statut « calibré » distinct de « validé » | F7 |
| F11 | Base de matériaux (minimale) | Propriétés sourcées et réutilisables | M | API + PostgreSQL | Fiches saisies par l'utilisateur ; une petite bibliothèque publique sourcée | Interpolation de tables, lois T-dépendantes | Aucune valeur sans source ; unités vérifiées ; domaine de validité contrôlé au lancement | F2 |
| F12 | Visualisation 1D | Comprendre les résultats | M | Web (ECharts existant) | | Courbes temporelles, profils, carte espace-temps, sondes, comparaison | Valeurs affichées = valeurs du moteur ; tableau équivalent ; tests axe-core | F7 |
| F13 | Copilote IA v1 | Description → spec (1D, ou géométrie 2D/3D par primitives et opérations booléennes), questions, hypothèses, choix de la dimension, explications | É | Passerelle LLM + outils du livrable 6 | Description utilisateur | Appels d'outils typés | Banc d'essai : D1–D6 et au moins 6 exercices du cours ; **zéro valeur écrite sans source** | F1–F12, F17–F20 |
| F14 | Dossier de simulation | Traçabilité exigée par le prompt (§8) | M | WeasyPrint (existant) | | | Contient : problème, hypothèses, équations, paramètres et sources, géométrie, maillage, solveur, résultats, diagnostics, incertitudes, version du moteur ; PDF/UA balisé | F3, F8 |
| F15 | Crédits et quotas | Préparer la facturation au calcul | M | API | | Estimation avant run, débit à la fin | Un run ne peut pas consommer plus que les crédits réservés | F7 |
| F16 | Interface FR / EN | Exigence du prompt (§9) | M | Web | | | Aucun texte en dur ; les deux langues complètes | |
| F17 | Géométrie 2D/3D et sélections | Décrire des pièces réelles | É | Gmsh (OpenCASCADE), processus séparé | Dimensions ; fichiers STEP | Primitives, opérations booléennes, fragmentation (interfaces conformes), groupes physiques nommés | Aires et volumes contre valeurs analytiques ; import STEP d'un fichier de référence | F1, F2 |
| F18 | Maillage | Discrétiser la géométrie | M | Gmsh | Taille cible, raffinements | Maillage non structuré, champs de taille, ordre 1 ou 2 | Indicateurs de qualité des éléments ; convergence en raffinant | F17 |
| F19 | Physiques par éléments finis | Chaleur (stationnaire, transitoire), diffusion, élasticité linéaire, thermomécanique séquentielle | É | **scikit-fem** (P1/P2), solveurs creux SciPy (direct et itératif) | Matériaux par domaine, conditions par frontière | Formes faibles (§12.2), Euler implicite, factorisation unique, couplage par terme de dilatation | Barre §8.2 (ordre 2) ; plaque trouée §8.3 (Kirsch) ; solution manufacturée 2D ; concordance 1D/2D sur un cas réductible ; D5, D6 | F17, F18, F6 |
| F20 | Visualisation de champs 2D/3D | Lire les résultats spatiaux | É | vtk.js (client), PyVista et meshio (serveur), stockage objet | Champs du moteur (VTU/XDMF) | Cartes, coupes, isolignes, isosurfaces, déformée, animation, sondes, profils | Valeur sondée = valeur du moteur ; export VTK lisible dans ParaView ; alternative accessible (tableau des sondes) | F19 |
| F21 | Isolation et files de calcul | Runs longs sans bloquer les autres, sécurité | É | Conteneurs par run, files par moteur, plusieurs workers | | | Run sans accès réseau (test) ; dépassement mémoire ou durée arrêté proprement ; un run long ne bloque pas les runs 1D | Audit point 3 |

## 4. Exigences non fonctionnelles

| Domaine | Exigence |
|---|---|
| Fiabilité scientifique | Chaque moteur a sa suite de tests de référence en CI ; un échec bloque la mise en production |
| Reproductibilité | Même spec + même version de moteur = même empreinte et mêmes résultats (à la tolérance numérique près) |
| Performance | Un run 1D typique (D1–D4) se termine en moins de 10 s ; D5 en moins de 2 min ; D6 en moins de 10 min sur 4 cœurs **(objectifs, à mesurer)** |
| Isolation | Runs dans des conteneurs sans réseau, avec limites CPU, RAM, durée |
| Sécurité | Celle de l'existant (Argon2id, sessions, RLS) + aucune exécution de code issu du LLM + grammaire d'expressions restreinte |
| Accessibilité | Niveau actuel maintenu : axe-core sans violation « serious » ou « critical », clair et sombre |
| Disponibilité | Pas d'engagement de disponibilité contractuel au MVP |

## 5. Hors périmètre du MVP

FEniCSx, couplages non linéaires forts (cuisson d'une pièce épaisse, §13.5) et calcul parallèle MPI (juste après le MVP) ; viscoélasticité, superposition temps-température ; maillages de plus de quelques centaines de milliers d'inconnues ; flowsheets et thermodynamique des mélanges (phase 4) ; CFD ; atomistique (phase 5) ; jumeau numérique et connecteurs industriels (phase 6) ; facturation par carte bancaire (crédits attribués manuellement au MVP) ; SSO ; déploiement privé.

## 6. Définition de « terminé » pour chaque fonctionnalité

Tests unitaires ; tests scientifiques contre la référence citée ; test d'intégration API ; démonstration exécutée et enregistrée (pas de capture d'écran retouchée) ; documentation utilisateur FR/EN ; mise à jour du graphe de code (`graphify update .`).
