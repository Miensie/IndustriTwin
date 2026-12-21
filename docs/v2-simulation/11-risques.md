# 11 | Analyse des risques

> Livrable 11. Probabilité et impact : F faible, M moyen, É élevé.

## 1. Risques scientifiques

| Risque | Prob. | Impact | Parade |
|---|---|---|---|
| Un résultat faux mais plausible est utilisé pour une décision industrielle | M | É | Statuts de confiance calculés (livrable 3 §5) ; suite de vérification en CI ; avertissements G1–G13 ; CGU limitant la responsabilité ; dossier qui expose hypothèses et sources |
| Le LLM invente une propriété ou une constante | É sans garde-fou | É | `source` obligatoire sur chaque valeur ; table de constantes versionnée ; banc d'essai avec indicateur « valeurs sans source = 0 » |
| Valeurs pédagogiques du cours prises pour des données réelles | M | M | Marquées « illustratives » (G12) ; aucun résultat au-delà d'« exploratoire » |
| Extrapolations hors domaine (Arrhenius à travers Tf, WLF à travers Tg) | M | É | Domaines de validité dans la base de matériaux ; contrôle au lancement |
| Base de matériaux pauvre, donc l'utilisateur ne trouve pas ses données | É | M | Commencer par la saisie utilisateur et l'import de fiches ; enrichir la base publique avec des sources ouvertes vérifiées ; partenariats fournisseurs |
| Couverture insuffisante en procédés (non traité par le cours) | É | M | Phase 4 seulement après besoin confirmé ; s'appuyer sur IDAES plutôt que tout construire |

## 2. Risques techniques

| Risque | Prob. | Impact | Parade |
|---|---|---|---|
| Moteurs difficiles à installer et à maintenir (FEniCSx, PETSc, MPI) | É | M | Images Docker officielles ou conda-forge épinglées ; une image par moteur ; suite de vérification par image |
| Incompatibilités de versions Python (API en 3.14, moteurs plus anciens) | M | M | Moteurs dans leurs propres images, contrat d'échange par fichiers et JSON |
| Développement sous Windows : le backend tourne déjà dans WSL (ADR 0002), FEniCSx sous Windows est limité | M | F | Tout le calcul dans Docker/WSL |
| Évasion d'un conteneur de calcul, déni de service par un run | F | É | Conteneurs sans réseau, non root, limites cgroups, délai dur ; gVisor pour l'Enterprise |
| Injection d'instructions via documents joints | M | M | Contenu joint traité comme donnée ; confirmation de l'utilisateur pour les actions coûteuses |
| Dépendance à un fournisseur de LLM (prix, disponibilité, comportement) | M | M | Passerelle multi-fournisseurs ; banc d'essai rejoué à chaque changement de modèle |
| Développeur unique : charge et continuité, aggravée par un MVP qui va jusqu'à la 3D | É | É | Version intermédiaire 1D après la tranche 1.5 pour obtenir des retours tôt ; 3D limitée au linéaire (scikit-fem) dans le MVP ; documentation et ADR ; tests qui servent de spécification |

## 3. Risques juridiques

| Risque | Prob. | Impact | Parade |
|---|---|---|---|
| Violation de licence GPL/AGPL lors d'un déploiement privé | M | É | Composants GPL en processus séparés ; pas d'OpenModelica avant analyse ; **avis d'avocat avant toute offre sur site** (livrable 5 §2) |
| Responsabilité en cas de dommage lié à une simulation | F | É | CGU (outil d'aide, l'ingénieur reste responsable) ; statuts de confiance ; assurance responsabilité civile professionnelle |
| Données industrielles confidentielles des clients | M | É | Chiffrement au repos, RLS, hébergement européen, journal d'audit ; aucune donnée client envoyée à un LLM sans accord contractuel ; option de modèle auto-hébergé |
| Protection des données personnelles (RGPD en Europe, loi n° 2013-450 en Côte d'Ivoire) | M | M | Registre des traitements, DPA avec les sous-traitants (hébergeur, fournisseur de LLM) **(textes à vérifier avec un juriste)** |
| Utilisation de marques tierces (COMSOL, Aspen Plus) dans la communication | F | M | Comparaisons factuelles et sourcées seulement, sans logos |
| Statut juridique : activité aujourd'hui en freelance | M | M | Créer une société avant de facturer des entreprises à l'international **(conseil à prendre)** |

## 4. Risques commerciaux

| Risque | Prob. | Impact | Parade |
|---|---|---|---|
| Les ingénieurs ne font pas confiance à une IA pour modéliser | É | É | L'IA propose, l'ingénieur valide ; transparence totale (équations, sources, convergence) ; mode graphique complet sans IA |
| Concurrence d'éditeurs établis qui ajoutent des assistants IA | É | É | Spécialisation (matériaux, plasturgie, vieillissement, migration) ; prix ; rigueur visible |
| Coût IA supérieur au revenu par utilisateur gratuit | M | M | Quotas d'études IA dans l'offre gratuite ; petits modèles ; cache |
| Cycle de vente long dans l'industrie | É | M | Commencer par les individus, laboratoires et PME (achat en ligne) |
| Paiement international depuis la Côte d'Ivoire | M | M | Prestataire de paiement acceptant les marchands de la zone, plus Mobile Money pour l'Afrique **(options à étudier)** |
