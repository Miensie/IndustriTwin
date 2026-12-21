# 04 | Architecture technique

> Livrable 4. Part du code INDUSTRIA TWIN existant (audit : [audit-code-existant.md](audit-code-existant.md)) et des décisions déjà validées dans `docs/adr/0001` (monolithe modulaire, file de jobs PostgreSQL, authentification maison, cloud européen). Ces décisions restent bonnes pour le pivot ; je ne propose de les changer que là où la simulation lourde l'impose.

## 1. Vue d'ensemble

```
Navigateur (Next.js, TypeScript, Tailwind)
  │  REST + SSE (progression des runs, flux de l'agent)
  ▼
API FastAPI : monolithe modulaire                         PostgreSQL 17 (RLS par organisation)
  ├── identité, organisations, rôles, audit   (existant)  ├── comptes, projets, audit   (existant)
  ├── études et ModelSpec versionnées         (nouveau)   ├── study_versions + spec    (étendu) 
  ├── matériaux sourcés et versionnés         (nouveau)   ├── matériaux + sources        (nouveau)
  ├── runs, file de jobs, crédits             (étendu)    ├── runs + file SKIP LOCKED    (existant)
  ├── agent IA : orchestrateur + outils       (nouveau)   └── conversations, actions IA  (nouveau)
  └── passerelle LLM (clés côté serveur)      (nouveau)
  │                                                       Stockage objet S3 (maillages, champs, VTK)
  ▼  file de jobs PostgreSQL                               
Workers de calcul, un pool par image de moteur
  ├── engine-core   : NumPy, SciPy, SymPy (EDO, 1D, incertitudes, calibration)    phase 1
  ├── engine-fem    : Gmsh, scikit-fem, meshio, PyVista (2D/3D légers)            MVP
  ├── engine-fenicsx: DOLFINx, PETSc, MPI (grands modèles, non linéaire)          2b
  ├── engine-process: IDAES/Pyomo, thermo, CoolProp                               phase 4
  └── engine-atom   : LAMMPS, ASE, Quantum ESPRESSO                               phase 5
  chaque run : conteneur isolé, sans réseau, non root, limites CPU/RAM/durée/disque
```

## 2. Ce qu'on garde, ce qu'on change

| Brique existante | Décision | Raison |
|---|---|---|
| Comptes, sessions, Argon2id, organisations, rôles, invitations, RLS, journal d'audit | **Garder tel quel** | Fonctionne, testé (isolation multi-tenant en base), indépendant du domaine |
| `sim-core` : contrat `Model`, `simulate`, validation, empreinte, avertissements de domaine | **Garder et généraliser** en `ModelSpec` + moteur 1D | Les principes (SI interne, bornes physiques, domaine validé, empreinte) sont exactement ceux du prompt |
| Modèles M1 (cuve chauffée), M2 (échangeur), M3 (CSTR) | **Garder comme gabarits** de la bibliothèque, futurs modèles de référence du module procédés | Déjà validés contre des solutions analytiques |
| File de jobs PostgreSQL (`claim_next_run`, `SKIP LOCKED`, `reap_stale_runs`) | **Garder**, étendre : file par type de moteur, priorité, équité entre organisations | Suffisant pour des centaines de runs par heure ; Redis n'apporte rien tant que la file n'est pas le goulot |
| Worker : processus enfant, délai 60 s, 1 Gio | **Remplacer l'isolation** par des conteneurs ; **limites par offre** (minutes et Gio) | Un run éléments finis dure des minutes ; un processus enfant n'isole ni le réseau ni le système de fichiers |
| Résultats en JSON dans PostgreSQL | **Garder pour les séries 1D** ; champs 2D/3D en stockage objet (XDMF/VTU) | Un champ 3D pèse des dizaines de Mo |
| Écrans Next.js : courbes ECharts, tableau équivalent, comparaison, champs avec unités, équations, vue 3D | **Garder** ; ajouter arbre du modèle, panneau conversationnel, visualisation de champs | Accessibilité déjà testée (axe-core, clair et sombre) |
| Rapport PDF/UA balisé (WeasyPrint) | **Garder**, étendre au dossier de simulation complet | Exigence du prompt (§8) |
| Vocabulaire « jumeaux » (`twins`, `twin_versions`) | **Renommer** en `studies`, `study_versions` par une migration (fait : migration 0003) | Le produit n'est plus un jumeau numérique (le jumeau devient la phase 6) |

## 3. Choix techniques justifiés

| Sujet | Choix | Alternative écartée | Pourquoi |
|---|---|---|---|
| Frontend | Next.js + TypeScript + Tailwind (existant) | | Déjà en place et testé |
| Visualisation 3D de champs | **vtk.js** pour maillages et champs ; Three.js / React Three Fiber (existant) pour la géométrie | Rendu serveur en images | vtk.js lit les formats VTK nativement et fait coupes et isosurfaces côté client **(licence BSD à vérifier)** |
| Diagrammes de flowsheet | React Flow **(licence MIT à vérifier)** | Canvas maison | Éditeur de graphes mûr |
| Backend | FastAPI, Pydantic, SQLAlchemy, Alembic (existant) | | |
| Temps réel | **Server-Sent Events** pour progression et flux de l'agent | WebSockets | Unidirectionnel suffit, passe les proxys, plus simple ; WebSockets seulement si l'édition collaborative simultanée arrive |
| File de jobs | PostgreSQL (existant) | Redis + Celery | Une dépendance de moins ; transactions et RLS dans la même base |
| Stockage objet | S3 compatible (fournisseur européen) | Disque local | Champs volumineux, export, conservation |
| Unités | `pint` (existant) + vérification dimensionnelle des expressions (`sim_core.expressions`, arbre `ast` en liste blanche + `pint`) | | §2 du cours : la majorité des erreurs viennent des unités |
| Moteurs | Images Docker séparées, une par famille | Tout dans le même environnement Python | FEniCSx s'installe par conda ou Docker, avec ses propres versions de Python, PETSc et MPI ; découpler ces versions de celles de l'API (Python 3.14) évite des conflits **(compatibilité de chaque moteur avec Python 3.14 à vérifier)** |
| Isolation des runs | Conteneur par run : réseau coupé, système de fichiers en lecture seule sauf un dossier de travail, utilisateur non root, cgroups CPU/RAM/PID, délai dur, seccomp par défaut | Processus enfant (actuel) | Exigence « environnements isolés avec limites de ressources » ; gVisor ou Kata à évaluer pour l'offre Enterprise |
| Orchestration | Phase 1-2 : Docker sur des serveurs dédiés pilotés par le worker ; phase 3+ : Kubernetes (Jobs) quand plusieurs nœuds de calcul | Kubernetes dès le début | Coût d'exploitation trop élevé pour une équipe d'une personne |
| Couche IA | Passerelle interne : une interface `LLMProvider` (Anthropic, OpenAI, modèles ouverts via un serveur compatible), clés en variables d'environnement serveur, journal des appels, quotas par organisation | Appels directs depuis le navigateur | Exigence « clés côté serveur » et indépendance des fournisseurs |
| Observabilité | Logs structurés JSON, métriques Prometheus, traces OpenTelemetry | | Facturation au temps de calcul : il faut mesurer finement |

## 4. Moteur 1D générique : le cœur de la phase 1

C'est la pièce nouvelle la plus importante de la phase 1. Elle remplace l'écriture d'un modèle Python par cas.

- **Entrée** : une `ModelSpec` 1D (géométrie plan, cylindre ou sphère ; une ou plusieurs couches ; espèces et température ; réactions ; conditions aux limites).
- **Discrétisation** : méthode des lignes, volumes finis conservatifs (coefficients aux demi-nœuds, §6.4 du cours), maillage raffinable près des interfaces.
- **Intégration** : `solve_ivp` BDF par défaut, `jac_sparsity` bandée fournie automatiquement, événements pour « temps pour atteindre un seuil ».
- **Couplages** : propriétés fonctions de l'état (D(C), k(T), cp(T)), termes source cinétiques, conditions de partage et de perte en surface (§6.2, §11).
- **Vérification intégrée** : chaque run peut lancer automatiquement la même spec à deux résolutions et rapporter l'ordre observé (§10.2).

Ce moteur couvre seul les chapitres 4 à 7 et 11 du cours, soit l'essentiel du MVP.

## 5. Modèle de données : ajouts

| Table | Contenu | Notes |
|---|---|---|
| `studies` | Ex-`twins` : nom, projet, organisation | Migration de renommage |
| `study_versions` | Ex-`twin_versions` ; reçoit en tranche 1.1 une colonne `spec` (ModelSpec JSON validé), numéro, auteur, empreinte | Immuable (insert seulement, déjà le cas) |
| `materials`, `material_versions`, `property_values` | Propriété, valeur ou loi, unité, domaine de validité (T, P), incertitude, **source obligatoire**, statut (publiée, personnelle, illustrative) | Bibliothèque publique (lecture pour tous) + bibliothèques d'organisation (RLS) |
| `datasets` | Mesures importées (CSV/XLSX) pour calibration et validation | |
| `runs` | Étendu : moteur, image et version du moteur, ressources consommées, statut de confiance, clé des artefacts | |
| `artifacts` | Fichiers en stockage objet liés à un run | |
| `conversations`, `agent_actions` | Messages et chaque appel d'outil de l'IA (entrée, sortie, validation, auteur de la confirmation) | Traçabilité de ce que l'IA a modifié |
| `credit_ledger` | Crédits achetés et consommés par organisation | Base de la facturation au calcul |

## 6. Sécurité : points propres à ce produit

1. **Aucune exécution de code produit par le LLM.** L'IA n'a accès qu'à des outils typés qui modifient une `ModelSpec` ; la `ModelSpec` est validée puis traduite par un adaptateur écrit et testé par nous.
2. **Expressions saisies par l'utilisateur** (ex. k(T) = A·exp(−Ea/RT)) : analysées par le module `ast` de Python avec une liste blanche de nœuds (pas d'`eval`, pas d'attributs, liste blanche de fonctions), vérifiées dimensionnellement par `pint`, puis évaluées avec NumPy. SymPy n'est pas utilisé pour lire les expressions : `sympify` repose sur `eval` (fait en tranche 1.1). Le prompt de la première conception listait déjà « langage d'équations utilisateur sûr » comme étude nécessaire.
3. **Fichiers CAO importés** : traités dans un conteneur sans réseau, taille et complexité bornées.
4. **Injection d'instructions** via documents joints ou descriptions : le contenu joint est traité comme donnée ; les actions coûteuses ou destructrices de l'agent demandent confirmation de l'utilisateur.
5. **Facturation** : le coût estimé est affiché et réservé avant le lancement ; un run ne peut pas dépasser les crédits réservés (arrêt propre au plafond).
