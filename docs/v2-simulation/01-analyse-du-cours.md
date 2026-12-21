# 01 | Analyse du cours et cartographie des fonctionnalités

> Livrable 1. Source : « Modélisation et simulation numérique des phénomènes physiques et chimiques dans les matériaux » (102 pages, 15 chapitres, annexes A à C). Lu en entier par extraction du texte ; les pages 58 et 100 contiennent presque uniquement des figures et n'ont pas été examinées visuellement.

## 1. Ce que le cours apporte au produit

Le cours n'est pas seulement une liste d'équations. Il fournit quatre choses directement transposables dans une plateforme :

| Apport | Où dans le cours | Traduction produit |
|---|---|---|
| **Une démarche en 7 étapes** : phénomène, modèle physique, modèle mathématique, modèle numérique, programme, confrontation à l'expérience, exploitation | §1.1 | Le parcours utilisateur et l'arbre du modèle suivent ces étapes. L'agent IA pose les questions de chaque étape dans cet ordre. |
| **Des cas de référence avec solution exacte** | §3.3, 4.3, 5.2, 5.4, 6.2.1, 6.3, 6.5, 7.2, 8.2, 8.3, 10.2, 10.3, 11.3 | La suite de vérification du moteur (tests scientifiques). Chaque moteur doit retrouver ces solutions avec l'ordre de convergence attendu. |
| **Des garde-fous scientifiques explicites** : nombres sans dimension avant de simuler, stabilité, raideur, effet de compensation A/Ea, extrapolation d'Arrhenius, calibrer n'est pas valider, singularités de contrainte | encadrés « À vérifier », « Ce que le modèle néglige », §1.4, 4.2, 4.6, 10.5, 12.4.4 | Des règles codées dans le moteur et dans l'agent de vérification (avertissements automatiques, refus motivés). |
| **Un pont COMSOL vers Python** (Gmsh, scikit-fem, PyVista, FEniCSx) avec tableaux de correspondance | §12.1, 12.6, 13.8 | L'arbre du modèle « à la COMSOL » et le choix des moteurs éléments finis. |

## 2. Cartographie : chapitre par chapitre

Légende complexité : **F** faible, **M** moyenne, **É** élevée, **TÉ** très élevée.

| § | Contenu | Équation / méthode | Fonctionnalité produit | Complexité | Phase |
|---|---|---|---|---|---|
| 1.3 | Bilan de conservation, lois de comportement | ∂u/∂t = −∇·J + S | Noyau générique « physique = bilan + loi de flux + source » | M | 1 |
| 1.4 | Nombres sans dimension (Fo, Bi, Da, Pe) | Calculs algébriques | **Pré-analyse automatique** : avant tout calcul, la plateforme calcule Bi, Fo, Da, Pe et en déduit la physique dominante (ex. Bi < 0,1 : modèle à capacité concentrée suffisant) | F | 1 |
| 2 | Unités SI à l'intérieur, conversion à l'affichage | | Déjà en place (`pint` dans `sim-core`) ; à étendre aux expressions saisies | F | 1 |
| 3.1 | Erreurs de troncature et d'arrondi | | Diagnostic numérique dans le rapport de run | F | 1 |
| 3.2–3.4 | Euler explicite/implicite, RK4, `solve_ivp` (RK45, DOP853, BDF, Radau, LSODA), raideur (Robertson) | `solve_ivp` | Solveur EDO (déjà en place) + **détection de raideur** : si RK45 dépasse un budget d'évaluations, proposer BDF/Radau | F | 1 |
| 3.5 | Systèmes linéaires, racines (`brentq`), ajustement (`curve_fit`) | | Outils « temps pour atteindre un seuil » (événements de `solve_ivp`) et calibration | F | 1 |
| 4.1–4.2 | Ordre n, Arrhenius, identification de k(T) puis Ea, A | `curve_fit`, régression ln k / (1/T) | **Bibliothèque cinétique** + **identification Arrhenius** avec intervalle de confiance sur Ea et alerte « effet de compensation » | M | 1 |
| 4.3 | Réactions consécutives A → B → C | EDO, solution analytique de B | Réseau de réactions défini par l'utilisateur (stoechiométrie + lois de vitesse) | M | 1 |
| 4.4 | Kamal-Sourour (autocatalyse), DSC, Kissinger | EDO avec T(t) imposée | Modèle de réticulation + **outil Kissinger** sur données DSC | M | 1 |
| 4.5 | Polymérisation radicalaire, AEQS, effet de gel | EDO raide (BDF) | Modèle de polymérisation ; avertissement « kt constant : effet Trommsdorff non représenté » | M | 1 |
| 4.6 | Extrapolation d'OIT, limites d'Arrhenius | Régression | **Garde-fou** : refus de présenter une extrapolation qui traverse une transition (Tf, Tg) sans avertissement | F | 1 |
| 5.1–5.3 | Équation de la chaleur 1D, FTCS (r ≤ 1/2), Euler implicite, Crank-Nicolson, méthode des lignes | Différences finies, `scipy.sparse` | **Moteur 1D générique** (méthode des lignes + BDF) ; schémas explicites réservés à la pédagogie | M | 1 |
| 5.4 | Granulé sphérique, convection (Robin), solution en série | Coordonnées sphériques, nœud fictif | Géométries 1D plan / cylindre / sphère ; conditions Dirichlet, Neumann, Robin | M | 1 |
| 5.5 | Conduction 2D, laplacien par produit de Kronecker | Différences finies 2D | Remplacé par les éléments finis en phase 2 (géométries réelles) | M | 2 |
| 6.1–6.2 | Fick, migration film → liquide, coefficient de partage K, bilan de masse | Méthode des lignes + condition d'interface | **Modèle de migration** (emballage alimentaire) : très proche du métier de l'utilisateur (additifs, plasturgie) | M | 1 |
| 6.3 | Identification de D par sorption | `curve_fit` sur série de Crank | Calibration de D sur prise de masse ; alerte « diffusion non fickienne » si la courbe n'est pas linéaire en √t | M | 1 |
| 6.4 | D(C) non linéaire, jacobienne creuse | BDF + `jac_sparsity` | Propriétés dépendant de l'état (D(C), k(T), cp(T)) dans le moteur 1D | M | 1 |
| 6.5 | Perméation, temps de retard, multicouches | θ = L²/6D, résistances en série | **Multicouche** (PE/EVOH/PE) avec continuité du flux et partage aux interfaces | É | 1 |
| 7.1–7.2 | Réaction-diffusion, module de Thiele, oxydation limitée par la diffusion (DLO) | cosh, méthode des lignes | Couplage réaction-diffusion 1D ; indicateur Thiele | M | 1 |
| 7.3 | Turing (Gray-Scott) 2D | Différences finies périodiques | Démonstration pédagogique, pas prioritaire | M | 3+ |
| 8.1 | Lois de mélange (Voigt, Reuss, Halpin-Tsai), masse ↔ volume | Algébrique | **Calculateur de composite** (masterbatch, charges CaCO₃) | F | 1 |
| 8.2–8.3 | MEF 1D (barre), MEF 2D (plaque trouée, Kirsch) | Assemblage K u = F | Cas de vérification du moteur éléments finis | M | 2 |
| 8.4 | Maxwell, Kelvin-Voigt, Zener, série de Prony (`nnls`) | EDO, moindres carrés positifs | **Identification de Prony** sur données de relaxation | M | 2 |
| 8.5 | Superposition temps-température, WLF | Décalage en log | Courbe maîtresse ; alerte « matériau thermorhéologiquement simple ? » | M | 2 |
| 9.1–9.2 | Dynamique moléculaire LJ 2D, Verlet, g(r), MSD, D (Einstein) | Verlet vitesses | Module atomistique (pédagogique en interne ; LAMMPS pour le réel) | É | 5 |
| 9.3–9.4 | Monte Carlo Metropolis (Ising), marche aléatoire | Metropolis | Idem | M | 5 |
| 9.5 | DFT, ASE, potentiels appris | Outils externes | Adaptateurs Quantum ESPRESSO / ASE ; spectre IR théorique d'un additif (utile en FTIR) | TÉ | 5 |
| 10.2 | Ordre de convergence observé | p = log(e1/e2)/log(h1/h2) | **Étude de convergence automatique** (maillage et pas de temps) | M | 1 |
| 10.3 | Solutions manufacturées | Terme source symbolique | Tests du moteur générés avec SymPy | M | 1 |
| 10.4 | Propagation d'incertitudes Monte Carlo, corrélations de rang | Tirages + rangs de Spearman | **Module d'incertitudes** et **analyse de sensibilité** | M | 1 |
| 10.5 | Calibration, paramètres corrélés | `curve_fit`, covariance | **Calibration** avec covariance et avertissement « calibrer n'est pas valider » | M | 1 |
| 11 | Étude de cas : durée de vie d'un PE stabilisé (D, k, H en Arrhenius) | Réaction-diffusion 1D + perte en surface | **Démonstrateur du MVP** : couvre cinétique, diffusion, V&V et comparaison à l'extrapolation naïve | M | 1 |
| 12.1–12.3 | Flux COMSOL avec Gmsh + scikit-fem : moule d'injection 2D (canaux, interface conforme, Euler implicite, sondes, coupes, balayage) | Formes faibles, `splu` | **Cas exemple du prompt** (refroidissement d'une pièce PE dans un moule) : démonstrateur de la phase 2 | É | 2 |
| 12.4 | Contraintes thermiques 3D (patte aluminium) | Chaleur puis élasticité couplée | Couplage thermomécanique séquentiel | É | 2 |
| 12.5 | Export VTK vers ParaView | `meshio`, PyVista | Export des résultats | F | 2 |
| 13.1–13.4 | FEniCSx : UFL, Basix, FFCx, DOLFINx, PETSc ; P2, groupes physiques Gmsh ; CG + AMG | Formes faibles UFL | Moteur éléments finis « grands modèles » | É | 2 |
| 13.5 | Cuisson d'une pièce époxy épaisse : chaleur + Kamal-Sourour couplés, Newton (SNES), pas adaptatif | Espace mixte, Newton | Couplage non linéaire fort ; **démonstrateur d'optimisation** (cycle de cuisson, exercice 11) | TÉ | 2–3 |
| 13.6 | MPI | `mpirun` | Calcul parallèle pour les offres Pro/Enterprise | É | 2+ |
| 14 | 11 exercices avec pistes | | **Banc d'essai de l'agent IA** : chaque exercice devient un scénario de test « langage naturel → modèle → résultat attendu » | M | 3 |

## 3. Garde-fous scientifiques extraits du cours

Ces règles deviennent des contrôles automatiques (agent de vérification et moteur). Chacune vient d'un passage précis du cours.

| # | Règle | Source | Contrôle produit |
|---|---|---|---|
| G1 | Estimer les ordres de grandeur et nombres sans dimension avant de simuler | §1.4, §15.3 | Pré-analyse obligatoire, affichée avant le premier run |
| G2 | Schéma explicite stable seulement si r = αΔt/Δx² ≤ 1/2 | §5.2 | Refus d'un schéma explicite instable ; méthode des lignes + BDF par défaut |
| G3 | Système raide : passer à BDF/Radau, fournir la structure creuse de la jacobienne | §3.4, §6.4 | Bascule automatique proposée ; `jac_sparsity` systématique |
| G4 | A et Ea sont corrélés : donner l'intervalle de confiance de Ea, ne pas extrapoler loin | §4.2 | Intervalle affiché ; avertissement hors gamme |
| G5 | Une extrapolation d'Arrhenius à travers une transition (fusion, Tg) n'a pas de sens | §4.6, §11 | Champ « transitions du matériau » ; refus ou avertissement fort |
| G6 | Masse ≠ volume pour les charges | §8.1 | Conversion explicite dans le calculateur de composite |
| G7 | Diffusion non fickienne si la prise de masse n'est pas linéaire en √t | §6.3 | Diagnostic sur les données de sorption |
| G8 | Calibrer n'est pas valider ; paramètres corrélés | §10.5 | Statut « calibré » distinct de « validé » ; matrice de corrélation affichée |
| G9 | L'ordre de convergence observé doit égaler l'ordre théorique | §10.2 | Étude de convergence et badge « vérifié » |
| G10 | Singularité de contrainte aux encastrements : ne pas lire le maximum brut | §12.4.4 | Avertissement en post-traitement mécanique |
| G11 | Superposition temps-température invalide à travers une transition ou pour un semi-cristallin | §8.5 | Avertissement lié à la catégorie de matériau |
| G12 | Les valeurs du cours sont des ordres de grandeur pédagogiques | encadrés « À vérifier », §11.5 | **Aucune valeur du cours n'entre dans la base de matériaux comme donnée réelle.** Elles servent de valeurs de test, marquées « illustratives » (le champ `illustrative_default` existe déjà dans `sim-core`) |
| G13 | Commencer simple : un modèle 1D bien compris avant un modèle 3D | §15.3 | L'agent propose d'abord la réduction de dimension quand la géométrie le permet |

## 4. Suite de vérification tirée du cours

Chaque ligne devient un test scientifique automatisé. Les tolérances seront fixées à l'implémentation (je ne les invente pas ici).

| Test | Référence exacte | Moteur visé |
|---|---|---|
| Décroissance d'ordre 1, stabilité d'Euler | y = y0 e^(−kt) (§3.2) | EDO |
| Robertson : BDF bien plus économe que RK45 | Comparaison d'évaluations (§3.4) | EDO |
| A → B → C | B(t) analytique (§4.3) | Cinétique |
| Kissinger retrouve Ea imposée | Ea du modèle (§4.4) | Cinétique + identification |
| Plaque refroidie entre deux plateaux | Série de Fourier (§5.2) ; ordre 2 (§10.2) | 1D chaleur |
| Granulé sphérique avec convection | Série avec valeurs propres (§5.4) | 1D sphère + Robin |
| Migration vers un puits parfait | Série de Crank (§6.2.1) | 1D diffusion |
| Sorption d'une plaque | Série de Crank (§6.3) | 1D diffusion + calibration |
| Temps de retard | θ = L²/6D (§6.5) | 1D diffusion |
| Multicouche en régime permanent | Résistances en série (exercice 4) | 1D multicouche |
| Oxydation stationnaire | cosh (§7.2) | Réaction-diffusion |
| Solution manufacturée | T* = sin(πx)e^(−t) + x (§10.3) | 1D générique |
| Antioxydant : consommation seule, perte seule | e^(−kt) et e^(−2Ht/e) (§11.3) | Réaction-diffusion + Robin |
| Barre à section variable | u(x) en logarithme (§8.2) ; ordre 2 | Éléments finis 1D |
| Plaque trouée | Kirsch : facteur proche de 3 (§8.3) | Éléments finis 2D |
| Moule d'injection : deux codes indépendants concordent | scikit-fem P1 contre FEniCSx P2 (§13.3) | Éléments finis 2D, vérification croisée |
| Ising 2D | Tc d'Onsager ≈ 2,269 (§9.3) | Monte Carlo (phase 5) |

## 5. Ce que le cours ne couvre pas (à compléter par d'autres sources)

Le prompt maître va bien au-delà du cours. Pour ces domaines, je n'ai pas de référence dans le document fourni, et il faudra des sources dédiées avant de concevoir les modèles :

- **Mécanique des fluides et CFD** (Navier-Stokes, turbulence) : seulement citée (OpenFOAM, §15.2).
- **Thermodynamique des mélanges, équilibres liquide-vapeur, opérations unitaires** (distillation, absorption, flowsheets) : absente. C'est tout le module « Process Simulation Studio ».
- **Rhéologie non newtonienne** et écoulement en filière ou en injection (remplissage) : seulement évoquée comme « négligée » (§12.3.4).
- **Cristallisation** (cinétique d'Avrami, chaleur latente) : seulement sous forme de cp apparent (§5.4, exercice 3).
- **Bioprocédés** (fermentation, Monod, stérilisation F0) : absents.
- **Électromagnétisme** : absent (le prompt le classe en extension future).

## 6. Conséquence pour le périmètre

Le cours couvre très bien un **noyau « matériaux et transferts »** : cinétique, chaleur, diffusion, réaction-diffusion, en 1D d'abord, puis en 2D/3D par éléments finis. C'est exactement le périmètre des phases 1 et 2 du prompt, et il est en plus aligné sur le métier de l'utilisateur (additifs, masterbatch, plasturgie). Le MVP du livrable 8 s'appuie donc sur ce noyau, en 1D puis en 2D/3D (décision de l'ADR 0003), et repousse la simulation de procédés (non couverte par le cours) à une phase ultérieure. Dans le tableau ci-dessus, la colonne « Phase » suit le découpage du prompt : depuis l'ADR 0003, les lignes linéaires marquées « 2 » (sauf §8.4 et §8.5) font partie du MVP.
