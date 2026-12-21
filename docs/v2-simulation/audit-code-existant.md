# Audit du code existant (INDUSTRIA TWIN, commit 7ff2350)

> Audit réalisé le 2026-12-21 avant le pivot. Rapport seulement : aucun code n'a été modifié.

**Ce que fait ce dépôt :** une plateforme SaaS (Next.js + FastAPI + PostgreSQL) où des organisations créent des « jumeaux » à partir de trois modèles scientifiques figés (cuve chauffée, CSTR, échangeur), lancent des runs exécutés par un worker isolé, et consultent courbes, comparaisons, export CSV et rapport PDF. Charge supposée : quelques organisations, quelques runs par minute, runs de moins de 60 s.

**Lu en détail :** `sim-core` (contrat, solveur), worker, sécurité, dépendances d'authentification, accès base, configuration, lancement d'un run, migrations des runs (file, RLS), liste des tests de simulation, CI. **Non lu :** le frontend, `auth.py` au-delà de la limitation des tentatives, `orgs.py`, `projects.py`, `report.py`, les modèles M1 à M3 et leurs tests.

## Constat général

Le code est sain. Les principes sont bons et directement utiles au pivot : unités SI internes avec `pint`, bornes physiques et domaine validé séparés, empreinte de reproductibilité, valeurs par défaut marquées « illustratives », isolation multi-tenant par RLS testée en base, file de jobs `SKIP LOCKED` avec récupération des runs bloqués, rôle applicatif sans `BYPASSRLS`. Aucun problème bloquant trouvé.

## À corriger

1. **Un run dont le processus de calcul plante reste « en cours » plusieurs minutes** (`apps/api/src/industria_api/worker.py`, fonction `_execute`)
   - **Ce que c'est :** le worker lance le calcul dans un processus enfant et attend son résultat par un tube (pipe).
   - **Problème :** si l'enfant meurt sans rien envoyer (plantage d'une bibliothèque compilée sous la limite mémoire, ou processus tué par le système), `receiver.poll()` rend « prêt » à cause de la fin du tube, puis `receiver.recv()` lève `EOFError`. L'exception remonte, la transaction n'est pas validée, et le run reste « running » jusqu'au passage de `reap_stale_runs`, qui ne réclame que les runs de plus de 2 × 60 + 60 = 180 s et passe une fois par minute : 3 à 4 minutes d'attente. (Comportement `poll` puis `EOFError` reproduit par un essai isolé avec `os._exit(1)` dans l'enfant.)
   - **Correctif :** entourer `receiver.recv()` d'un `try/except EOFError` qui traite le cas comme un échec (« le processus de calcul s'est arrêté sans résultat »). Trois lignes. Un test qui fait planter l'enfant (par exemple `os._exit(1)` via monkeypatch) le couvre.
   - **Si on ne fait rien :** l'utilisateur attend trois minutes un run déjà mort, sans explication utile.

2. **Le quota de runs actifs par organisation peut être dépassé** (`apps/api/src/industria_api/twins.py`, `start_run`)
   - **Ce que c'est :** avant de mettre un run en file, l'API compte les runs « en file » ou « en cours » de l'organisation et refuse au-delà de 3.
   - **Problème :** le comptage puis l'insertion ne sont pas protégés. Deux requêtes simultanées voient toutes les deux 2 runs actifs et en ajoutent chacune un : l'organisation en a 4. C'est le schéma classique « vérifier puis écrire ».
   - **Correctif :** prendre un verrou transactionnel par organisation avant le comptage : `SELECT pg_advisory_xact_lock(hashtext(:org_id))`. Une ligne ; le verrou se libère seul à la fin de la transaction.
   - **Si on ne fait rien :** sans gravité à la charge actuelle ; avec la facturation au calcul du pivot, le quota deviendra une limite payante et devra être exact.

3. **Le worker ne tiendra pas la charge des runs éléments finis** (`worker.py`, `config.py`)
   - **Ce que c'est :** un seul worker traite les runs un par un, chacun dans un processus enfant avec 60 s et 1 Gio maximum.
   - **Problème :** un run 2D/3D dure de quelques minutes à plusieurs heures. Avec un seul worker séquentiel, un run long d'une organisation bloque tous les autres ; et le processus enfant n'isole ni le réseau ni le système de fichiers.
   - **Correctif :** prévu dans l'architecture (livrable 4) : files par type de moteur, plusieurs workers (la fonction `claim_next_run` avec `SKIP LOCKED` le permet déjà), limites par offre, conteneur par run.
   - **Si on ne fait rien :** bloquant dès que les runs 2D/3D arrivent, donc dans le MVP (ADR 0003).

## Verdict

Sain. Corriger 1 et 2 dans la tranche 1.0 ; 3 est traité dans la tranche 1.6 du MVP.

## Non vérifié

- Frontend Next.js et tests Playwright : non lus.
- Je n'ai exécuté ni les tests ni la CI : ces constats viennent de la lecture du code.
- Le graphe de code (`graphify-out/`) date du commit `eeaa34f`, un commit avant `7ff2350` (modèle M2). Je n'ai pas pu le mettre à jour : `graphify` n'est pas installé sur ta machine et PyPI n'y est pas joignable depuis la session. À relancer chez toi : `uv tool install graphifyy` puis `graphify update .`
