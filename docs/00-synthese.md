# INDUSTRIA TWIN — Dossier de conception initial

> MODEL. SIMULATE. PREDICT. OPTIMIZE. · Première mission · 2026-12-19 · **En attente de validation : aucun code produit.**

## Sommaire

| # | Livrable | Document |
|---|---|---|
| 1–2 | Audit de l'environnement, diagnostic technique et sécurité | [01-audit-environnement.md](01-audit-environnement.md) |
| 3, 8 | Architecture cible, choix technologiques justifiés | [02-architecture-et-technologies.md](02-architecture-et-technologies.md) |
| 4 | Cahier des charges du MVP (dont les 5 modèles et leurs équations) | [03-cahier-des-charges-mvp.md](03-cahier-des-charges-mvp.md) |
| 5 | Modèle de données initial, permissions, quotas | [04-modele-de-donnees-et-permissions.md](04-modele-de-donnees-et-permissions.md) |
| 6–7 | Parcours UX/UI, design system | [05-ux-et-design-system.md](05-ux-et-design-system.md) |
| 9–11 | Roadmap, coûts d'exploitation, sécurité, risques | [06-roadmap-couts-risques.md](06-roadmap-couts-risques.md) |

## État des lieux

| Catégorie | Éléments |
|---|---|
| **Déjà opérationnel** | Poste de dev : Node 24, uv, Git, VS Code, WSL2. Outillage agent : Graphify, skills agent-skills. **Phase 0 :** monorepo, API FastAPI et page Next.js reliées, CI écrite (première exécution sur GitHub, résultat non consulté). **Phase 1 :** `sim-core` (contrat de modèle, solveur SciPy, garde-fous d'entrée, empreinte) avec M1 et M3 validés contre leurs solutions analytiques. **Phase 2 (API, sans interface) :** inscription, vérification d'e-mail, connexion, sessions, mot de passe oublié, profil ; organisations, invitations, rôles ; projets ; journal d'audit ; isolation par RLS testée en base. **Phase 3, tranche 1 (API) :** bibliothèque de modèles, jumeaux et versions immuables, scénarios, file de jobs PostgreSQL, worker isolé (délai 60 s, 1 Gio), résultats traçables, export CSV. **Tranche 2 (écrans) :** inscription, connexion, mot de passe oublié, projets, bibliothèque, studio (paramètres, versions, scénarios), résultats (courbes ECharts + tableau équivalent, avertissements, traçabilité). **Tranche 3 :** comparaison de deux runs (écarts signés, courbes superposées), rapport PDF/UA-1 balisé (WeasyPrint), test Playwright du parcours complet avec axe-core (clair et sombre), job e2e en CI. **M2 :** échangeur contre-courant stationnaire (ε-NTU et profil axial exact, validé contre une intégration numérique), résultats en profils le long de x, vue 3D accessible colorée par le profil (React Three Fiber). Code sur GitHub (Miensie/IndustriTwin). |
| **Incomplet** | Environnement : PostgreSQL 17 dans WSL, backend exécuté dans WSL (ADR 0002) ; e-mails seulement journalisés. Fait le 2026-12-19 : dépôt Git initialisé, Python 3.14 + NumPy/SciPy/pint installés et testés. Doublon Graphify (hooks + plugin dont le serveur MCP ne se connecte pas). |
| **À développer (MVP)** | Tableau de bord, équipe et paramètres à l'écran ; équations du PDF en vrai rendu mathématique (LaTeX brut pour l'instant) ; audit manuel NVDA ; validation PDF/UA avec PAC ; modèles M4, M5 ; cas tabulé Incropera pour M2 ; import CSV/XLSX ; calibration simple ; copilote avec garde-fous ; rapports PDF ; design system FR/EN |
| **Étude scientifique nécessaire** | Cas de référence de validation M2/M4/M5 ; extrusion non newtonienne ; fermentation brassicole ; procédés avec recyclage et DAE ; incertitude de calibration ; langage d'équations utilisateur sûr |
| **Versions futures** | Live twin (passerelle edge, OPC UA/MQTT en lecture seule, TimescaleDB) ; optimisation ; modèles hybrides et ML ; 3D générale ; FMU/Modelica ; OpenFOAM ; jumeau d'usine ; SSO ; facturation Stripe ; offre GxP |

## Décisions

Validées le 2026-12-19 et consignées dans [adr/0001-decisions-fondatrices.md](adr/0001-decisions-fondatrices.md) :

- monolithe modulaire FastAPI + Next.js en monorepo ;
- file de jobs PostgreSQL ;
- authentification maison ;
- cloud européen ;
- périmètre du MVP limité aux modèles M1–M5 ;
- développement réalisé par l'agent IA.
