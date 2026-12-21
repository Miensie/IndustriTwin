# 12 | Stratégie de commercialisation internationale

> Livrable 12. Les prix ci-dessous sont des **hypothèses de départ à tester** auprès des premiers utilisateurs, pas des tarifs étudiés sur un marché. La structure (offres, crédits) est plus importante que les montants.

## 1. Cible initiale

| Priorité | Segment | Pourquoi |
|---|---|---|
| 1 | Ingénieurs procédés et qualité en **plasturgie, compoundage, emballage** (PME) | Le cours couvre précisément leurs problèmes (refroidissement, migration d'additifs, vieillissement, charges) ; terrain que tu connais ; peu d'outils abordables |
| 2 | **Enseignants et étudiants** en génie des procédés et matériaux | Le cours est déjà un support pédagogique ; les démonstrateurs en deviennent les travaux pratiques ; ils deviendront les ingénieurs de demain |
| 3 | **Laboratoires et bureaux d'études** | Besoin de traçabilité et de rapports ; achat d'équipe |
| 4 | **Groupes industriels** | Offre Enterprise, déploiement privé, après la preuve sur les segments 1 à 3 |

Ordre géographique proposé : Afrique de l'Ouest francophone et France/Belgique/Québec (français, réseau existant, peu de concurrence en langue française), puis marchés anglophones dès que l'interface et la documentation anglaises sont complètes.

## 2. Offres

| Offre | Pour qui | Contenu (hypothèse) | Prix (hypothèse à tester) |
|---|---|---|---|
| **Découverte** | Tout le monde | Études 1D illimitées en petite taille, quelques études assistées par l'IA par mois, crédits de calcul offerts limités, statut « exploratoire » visible | Gratuit |
| **Individuel** | Étudiants, chercheurs, ingénieurs indépendants | Plus d'études IA, crédits mensuels, export du dossier | ~ 19 à 39 €/mois ; tarif académique réduit |
| **Pro** | Ingénieurs de bureaux d'études | Runs 2D/3D plus lourds, crédits plus élevés, priorité de file, bibliothèque de matériaux privée | ~ 99 à 199 €/mois par utilisateur |
| **Team** | Laboratoires, PME | Espace d'équipe, rôles, partage, crédits mutualisés, facture annuelle | Prix par utilisateur dégressif |
| **Enterprise** | Groupes industriels | Déploiement privé ou cloud dédié, SSO, modèle d'IA auto-hébergé, support, engagement de service | Sur devis |

**Prix adaptés au pouvoir d'achat** : grille réduite pour les pays à revenu intermédiaire, sur justification (domaine académique, adresse de facturation).

## 3. Facturation au calcul : les crédits

- **1 crédit = 1 vCPU-heure de calcul** (suggestion), avec coefficients pour la mémoire et, plus tard, le GPU.
- Coût de revient actuel ≈ 0,023 € par vCPU-heure (livrable 10) ; **prix de vente du crédit à fixer avec une marge suffisante pour couvrir infrastructure inactive, stockage et support** (un facteur 3 à 5 est une hypothèse courante, à confirmer).
- Les études assistées par l'IA sont comptées à part (quota par offre), puisque c'est le coût dominant au début.
- Estimation affichée avant chaque run ; crédits non consommés reportés sur une période limitée.

Ce mécanisme répond à l'exigence du prompt de facturer selon durée, cœurs, mémoire, GPU, taille et stockage, tout en restant lisible pour le client.

## 4. Acquisition

| Canal | Action |
|---|---|
| Contenu pédagogique | Publier les démonstrateurs du cours comme études publiques réexécutables (« simule toi-même le granulé, la migration, la durée de vie ») ; articles « du phénomène à la simulation » |
| Universités | Partenariat avec des écoles d'ingénieurs (dont l'INP-HB) : accès gratuit pour les cours, retours d'expérience, futurs utilisateurs |
| LinkedIn et communautés techniques | Études de cas courtes, en français puis en anglais |
| Webinaires | « Construire un modèle de vieillissement en 20 minutes », avec dossier de simulation à la clé |
| Salons et associations de la plasturgie et de l'emballage | Après le MVP |
| Bouche-à-oreille | Lien de partage d'une étude en lecture seule |

## 5. Indicateurs à suivre

Taux d'activation (première étude menée jusqu'au résultat) ; études IA abouties contre abandonnées ; questions posées par étude ; conversion gratuit → payant ; coût IA et calcul par utilisateur actif ; nombre de résultats montés au statut « vérifié ».

## 6. Déploiement privé et licences institutionnelles

À n'ouvrir qu'après : (1) l'avis juridique sur les licences GPL (livrable 5) ; (2) une image d'installation reproductible ; (3) une demande client réelle. Les licences institutionnelles (universités) peuvent, elles, démarrer dès la phase 1 en mode cloud.
