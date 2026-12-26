# ADR 0004 | Copilote v1 : passerelle, outils et garde-fous

- **Statut :** acceptée
- **Date :** 2026-12-25
- **Décideur :** agent IA pour les choix techniques, soumis à revue du responsable produit

## Contexte

Tranche 1.10 (docs/v2-simulation/06 et 09). Le copilote construit et exploite des études par
des outils structurés ; il ne calcule jamais, n'écrit jamais une valeur sans source et ne lance
rien sans accord. Cette ADR couvre la partie serveur (1.10a) et le panneau du site (1.10b).

## Décisions

| # | Décision | Conséquence |
|---|---|---|
| 1 | **Un orchestrateur unique** (un modèle, un jeu d'outils) au lieu de neuf agents | Coût et latence d'un seul fil ; les « rôles » du livrable 6 restent des consignes |
| 2 | **Passerelle en bibliothèque standard** (`urllib`) vers deux fournisseurs, choisis par le nom du modèle (`COPILOT_MODEL`) : Google Gemini (`gemini-3.8-flash` par défaut) ou Anthropic (`claude-*`). Conversations enregistrées au format d'Anthropic, traduites pour Gemini. Sans clé, le copilote répond 503 | Aucune dépendance ajoutée ; la passerelle est une fonction injectable, remplacée par un modèle scripté dans les tests |
| 3 | **Les outils appellent les fonctions des routes existantes** avec le contexte de l'utilisateur ; un outil hors de son rôle n'est pas proposé au modèle et est refusé s'il est appelé | Mêmes validations, quotas, RLS et journal d'audit que l'interface |
| 4 | **Source « user » vérifiée** : la valeur doit figurer dans les messages de l'utilisateur (ou dans la version précédente), dans la même unité ou convertie exactement ; un nombre écrit sans unité est comparé sur sa seule valeur ; « material_db » et « dataset » fermées au copilote ; aucune hypothèse « validated » nouvelle | « Zéro valeur sans source » contrôlé par le code, pas par la consigne |
| 5 | **Lancement d'un run = action « pending »** confirmée par un clic (`/api/copilot/actions/{id}/confirm`, permission de lancer) | Le modèle ne peut pas lancer seul un calcul coûteux |
| 6 | **Contrôle des nombres de la réponse** : chacun doit provenir d'un message de l'utilisateur ou d'un résultat d'outil, à l'arrondi près ; les autres sont rendus dans `unsourced` et journalisés (`answer_check`) | L'interface les signale ; le banc d'essai les compte |
| 7 | **Conversations privées à leur auteur** (RLS organisation + utilisateur), journal `agent_actions` d'une ligne par appel d'outil | Traçabilité de chaque action du copilote |
| 8 | **Panneau latéral de l'espace connecté** : il reste ouvert d'une page à l'autre, montre chaque action, les valeurs écrites avec leur source, les nombres sans origine et le bouton de confirmation | L'ingénieur vérifie avant de lancer |
| 9 | **Délai du proxy Next porté à 10 min** (`experimental.proxyTimeout`) | La limite par défaut de 30 s couperait un tour du copilote ; l'hébergeur devra accepter la même durée |
| 10 | **Banc d'essai séparé** (`apps/api/tests/bench_copilot.py`) : D1 à D6 et 5 cas pièges avec le vrai modèle, lancé à la main, plafonné par `BENCH_MAX_USD` | Payant, donc hors CI ; énoncés et résultats attendus vérifiés sans modèle par `test_copilot_bench.py` |

## Limites connues

- Tour synchrone, sans flux ; transaction ouverte pendant les appels au modèle.
- Les dimensions de géométrie (nombres sans source) ne sont pas vérifiées.
- Une conversion d'unité faite par le modèle dans sa réponse est signalée comme non sourcée.
- Offre gratuite de Gemini : quotas par minute et par jour, et échanges utilisés par Google pour améliorer ses produits. Réservée au développement avec des données non confidentielles ; offre payante avant l'ouverture à des clients.
