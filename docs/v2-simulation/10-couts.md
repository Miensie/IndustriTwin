# 10 | Estimation des coûts d'infrastructure et de calcul

> Livrable 10. Les prix d'hébergement ont fortement augmenté en 2026 et continuent de bouger : **toutes les valeurs ci-dessous sont des ordres de grandeur à revérifier au moment de commander.** L'ADR 0001 a retenu un cloud européen ; je prends Hetzner comme référence de prix parce que des prix récents sont publiés, pas comme choix définitif.

## 1. Prix de référence relevés (décembre 2026)

| Élément | Prix relevé | Source |
|---|---|---|
| Hetzner a relevé ses prix cloud le 15 juin 2026, avec des hausses de plus de 2,5× sur certaines familles | | https://northflank.com/blog/hetzner-cloud-server-price-increases |
| CCX13 (2 vCPU dédiés, 8 Go), Allemagne/Finlande | 42,99 €/mois (contre 15,99 € avant) | https://tech-insider.org/?p=56145 |
| CCX53 (32 vCPU dédiés) | 533,49 € HT/mois (contre 249,99 € avant) | https://wz-it.com/en/blog/hetzner-cloud-vs-dedicated-server/ |
| Claude Sonnet 5.5 | 2 $ / million de jetons en entrée, 10 $ en sortie | https://platform.claude.com/docs/en/about-claude/pricing |
| Claude Haiku 5.5 | 0,10 $ / 0,50 $ par million de jetons (requêtes de moins de 100 000 jetons) | https://www.anthropic.com/claude/haiku |

Déduction (calcul de ma part) : sur un CCX53, un vCPU dédié coûte environ 533,49 / 32 ≈ **16,7 € par mois**, soit environ **0,023 € par vCPU-heure** à pleine utilisation. Un serveur dédié physique (gammes AX/EX) est en général moins cher par thread que le cloud, au prix d'une souplesse moindre **(à chiffrer)**.

## 2. Coût d'un run, par type

Calcul de ma part : durée × cœurs × 0,023 €. Les durées sont des **ordres de grandeur supposés**, à remplacer par des mesures dès les premiers runs (la plateforme enregistrera le temps CPU de chaque run, comme le fait déjà le worker actuel).

| Type de run | Durée × cœurs supposés | Coût de calcul |
|---|---|---|
| Cinétique ou 1D (D1–D4) | quelques secondes × 1 cœur | < 0,001 € |
| Monte Carlo 1D, 1 000 tirages | quelques minutes × 1 à 4 cœurs | ~ 0,01 € |
| 2D scikit-fem (moule du §12.3) | 10 s à quelques minutes × 1 cœur | < 0,01 € |
| 3D FEniCSx, quelques centaines de milliers d'inconnues | 10 min à 1 h × 8 à 16 cœurs | 0,03 à 0,40 € |
| 3D non linéaire couplé, balayage de 20 cas | plusieurs heures × 16 à 32 cœurs | quelques euros |
| Dynamique moléculaire, DFT (phase 5) | heures à jours, éventuellement GPU | dizaines d'euros et plus |

**Constat important :** pendant les phases 1 à 3, le coût du copilote IA (de l'ordre de 1 à 2 USD par étude construite, livrable 6 §5) dépasse largement le coût du calcul. La tarification doit donc couvrir l'usage de l'IA autant que le temps de calcul.

## 3. Coûts fixes mensuels par phase

| Poste | MVP (1D à 3D) | Phase 2b (FEniCSx, MPI) | Phase 3 et au-delà |
|---|---|---|---|
| Serveur application (web, API, PostgreSQL) | 1 × CCX13 ≈ 43 € | 1 × CCX23 **(prix à vérifier)** | 2 serveurs + base gérée |
| Calcul | 1 serveur 8 à 16 vCPU pour les runs 2D/3D, plus les runs 1D : ≈ 150 à 300 € **(dimensionnement à mesurer)** | 1 serveur 16 à 32 vCPU, cloud ou dédié : 200 à 550 € | Pool élastique : variable, refacturé |
| Stockage objet + sauvegardes | ~ 10 € **(à vérifier)** | ~ 30 € | selon volumes |
| E-mail transactionnel, domaine, supervision | ~ 20 à 40 € **(à vérifier)** | idem | idem |
| LLM | variable : ~ 1 à 2 $ par étude | idem | idem, plus modèles ouverts auto-hébergés pour l'Enterprise (GPU) |
| **Total fixe hors LLM** | **≈ 230 à 400 €/mois** | **≈ 300 à 700 €/mois** | à dimensionner sur la demande |

Non inclus : temps de développement, assurance responsabilité civile professionnelle (importante pour un logiciel d'ingénierie), avocat (licences, CGU), comptabilité.

## 4. Règles pour préserver la marge

1. **Estimer avant, réserver, débiter après.** L'adaptateur de chaque moteur fournit une estimation (nombre d'inconnues, RAM, durée) ; les crédits sont réservés avant le lancement.
2. **Plafonds par offre** : durée maximale, cœurs, RAM, stockage, nombre d'études IA par mois.
3. **Files séparées** : les runs lourds ne bloquent pas les runs 1D de l'offre gratuite (et inversement).
4. **Mise en cache des résultats** : même empreinte = même résultat ; un run identique déjà calculé n'est pas recalculé (l'empreinte existe déjà dans `sim-core`).
5. **Mise en cache des prompts** et petit modèle pour les tâches simples : divise le coût de l'IA.
6. **Pas de GPU avant la phase 5** : aucun moteur des phases 1 à 3 n'en a besoin.
