# 05 — Parcours UX/UI et design system

> Livrables 6 et 7 · Statut : **proposition à valider**. Les maquettes visuelles seront produites à l'étape Prototype, après validation de ces fondations.

## 1. Parcours principal (MVP)

```mermaid
flowchart LR
  L[Landing] --> S[Inscription] --> V[Vérif. e-mail] --> O[Onboarding<br/>secteur · rôle · unités]
  O --> D[Dashboard]
  D --> P[Nouveau projet] --> T[Nouveau jumeau<br/>depuis la bibliothèque]
  T --> ST[Studio<br/>paramètres · fiche modèle]
  ST --> R[Lancer le run]
  R --> RES[Résultats<br/>courbes · hypothèses · convergence]
  RES --> SC[Scénario B] --> CMP[Comparaison]
  RES --> IMP[Importer mesures] --> FIT[Mesures vs simulation]
  CMP --> REP[Rapport PDF]
  RES -.-> AI[Copilote<br/>panneau latéral]
```

**Temps cible pour le premier résultat :** moins de 5 minutes après l'inscription, grâce à un projet d'exemple pré-rempli et clairement étiqueté « Démonstration ».

## 2. Architecture de navigation

- **Barre latérale** (repliable, tiroir sur mobile) : Dashboard · Projets · Bibliothèque de modèles · Data Hub · Rapports · *(séparateur)* · Équipe · Paramètres.
- **En-tête :** sélecteur d'organisation, recherche (⌘K sur macOS, `Ctrl+K` sur Windows/Linux), bouton du copilote, aide et documentation, menu du compte. **Cet ordre est identique sur toutes les pages**, pages publiques et authentification comprises (aide constante, SC 3.2.6) ; sur mobile, le copilote et l'aide restent dans l'en-tête.
- **Structure (landmarks) :** lien « Aller au contenu » visible au focus en tête de page ; `header`, `nav aria-label="Principale"`, `main`, `aside aria-label="Propriétés"`, `aside aria-label="Copilote"` ; un seul `h1` par page.
- **Fil d'Ariane** dans les écrans projet : `Projet › Jumeau › Version 3 › Scénario « +10 % vitesse »`, en `nav aria-label="Fil d'Ariane"` avec `aria-current="page"` sur le dernier élément.
- **Pages publiques :** landing, tarifs, connexion, inscription, documentation des modèles (fiches scientifiques publiques, qui servent aussi de levier SEO et de crédibilité).

## 3. Écrans clés

### Dashboard
Une ligne d'indicateurs **réels** (jumeaux, runs du mois, secondes CPU consommées sur le quota, stockage), puis « Reprendre » (derniers jumeaux ouverts), les runs récents avec leur statut et l'activité de l'équipe. **Pas de graphique décoratif :** un compteur à zéro affiche un appel à l'action (« Créer votre premier jumeau »), pas une courbe factice.

### Digital Twin Studio (manipulation du schéma optimisée ≥ 1280 px)

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Projet › Ligne pasteurisation › v3        [Enregistrer v4] [▶ Simuler]   │
├────────────┬─────────────────────────────────────────┬───────────────────┤
│ Bibliothèque│                                         │ Propriétés         │
│ ▸ Thermique │      [Cuve]──▶[Échangeur]──▶[Cuve]      │ Échangeur E-101    │
│ ▸ Réacteurs │                                         │ UA  [ 1 200 ] W/K  │
│ ▸ Bioprocédés│       canevas React Flow               │ Cr  calculé 0,82   │
│ ▸ Polymères │       (zoom, déplacement, connexion)    │ ⚠ hors domaine ?   │
│ (recherche) │                                         │ ▸ Équations        │
│             │                                         │ ▸ Hypothèses       │
├────────────┴─────────────────────────────────────────┴───────────────────┤
│ Console : validation ✓ 0 erreur · 1 avertissement · dernier run 2,1 s ✓  │
└──────────────────────────────────────────────────────────────────────────┘
```

- Pour un jumeau mono-équipement, le canevas est remplacé par la fiche du modèle et un schéma statique annoté.
- La validation des paramètres est **instantanée** (bornes, unités) et utilise les mêmes règles que le backend : le schéma est généré depuis la spec du modèle.
- **Clavier et lecteur d'écran (SC 2.1.1, 2.5.7, 4.1.2).** Le glisser-déposer n'est jamais le seul moyen, pour aucune opération :
  - **ajouter** : `Entrée` sur un composant de la bibliothèque ;
  - **parcourir** : `Tab` / `Maj+Tab` d'un nœud à l'autre ; `F6` passe d'une zone du Studio à l'autre (bibliothèque, canevas, propriétés, console) ;
  - **déplacer** : flèches sur le nœud qui a le focus (pas de 8 px, 40 px avec `Maj`) ;
  - **connecter, déconnecter, supprimer** : menu contextuel du nœud (« Connecter à… », « Déconnecter… », « Supprimer ») ; `Suppr` supprime, **uniquement quand le focus est sur un nœud ou une connexion** ;
  - **zoomer, recentrer** : boutons visibles « + », « − », « Ajuster » ; pan aux flèches quand le canevas lui-même a le focus.
- **Sémantique du canevas :** canevas en `role="application"` avec `aria-label="Schéma du procédé"` ; chaque nœud focusable avec un nom du type « Échangeur E-101, 2 entrées, 1 sortie » ; options d'accessibilité de React Flow activées (nœuds et arêtes focusables, libellés `ariaLabelConfig`).
- **Vue liste équivalente :** un onglet « Liste » présente les équipements et les connexions sous forme de tableaux éditables, synchronisés avec le canevas. Toute opération possible sur le canevas l'est aussi dans cette vue ; elle sert d'alternative textuelle au schéma.
- **Largeurs réduites (SC 1.4.10) :** sous 1024 px CSS — y compris sur grand écran zoomé à 200 % ou 400 % — les panneaux s'empilent et le canevas défile en 2D. **Aucune fonction d'édition n'est retirée** : paramètres, vue liste et lancement des runs restent disponibles ; seule la manipulation spatiale du schéma est réservée de fait aux grands écrans.

### Résultats d'un run
Bandeau d'état (✓ convergé · méthode BDF · 412 pas · 0,8 s), graphiques ECharts (sélection des variables par cases à cocher, unités sur les axes, zoom par champs min/max en plus du glisser, export PNG/CSV), onglets **Paramètres · Équations · Hypothèses & limites · Journal du solveur**. Les avertissements de domaine apparaissent *au-dessus* des graphiques, jamais en note de bas de page.

### Mobile (< 768 px)
Dashboard, listes, résultats (graphiques en pleine largeur, un par écran), rapports et copilote. Le studio s'ouvre sur la **vue liste** et le panneau Propriétés : paramètres, connexions et lancement des runs restent éditables. Seul le schéma est affiché en consultation, avec la mention « Le schéma se manipule sur un écran plus large ; tout reste modifiable dans la vue Liste ».

## 4. Design system

### 4.1 Principes visuels
- **Densité d'outil d'ingénierie :** beaucoup d'information lisible, alignements stricts, chiffres en police tabulaire.
- **La couleur porte un sens :** bleu électrique = action, cyan = donnée dynamique ou série principale, rouge, orange et vert = états. Pas de dégradé décoratif ni de glassmorphism. Pas de carte sans raison : on préfère les tableaux et les panneaux.
- **Toujours une unité** à côté d'une valeur physique.

### 4.2 Couleurs (contraste mesuré selon la formule WCAG 2.x)

| Jeton | Clair | Sombre | Contraste minimal mesuré (sur `bg` et `surface`, clair · sombre) |
|---|---|---|---|
| `bg` | `#F7F9FC` | `#0A1428` (bleu nuit) | — |
| `surface` | `#FFFFFF` | `#111E36` | — |
| `text` | `#0B1220` | `#E6EDF7` | 17,7:1 · 14,1:1 |
| `text-muted` | `#475569` | `#94A3B8` | 7,2:1 · 6,5:1 |
| `primary` (bleu électrique) | `#1D4ED8` | `#60A5FA` (texte) / `#2563EB` (fond bouton) | texte 6,3:1 · 6,5:1 ; texte blanc sur bouton 6,7:1 · 5,2:1 |
| `link` | `#1D4ED8` | `#60A5FA` | 6,3:1 · 6,5:1 |
| `accent` (cyan, données) | `#0E7490` | `#22D3EE` | 5,1:1 · 9,2:1 |
| `danger` | `#B91C1C` | `#F87171` | 6,1:1 · 6,0:1 |
| `warning` | `#B45309` | `#FBBF24` | 4,8:1 · 10,0:1 |
| `success` | `#15803D` | `#4ADE80` | 4,8:1 · 9,5:1 |
| `border-input` | `#64748B` | `#64748B` | 4,5:1 · 3,5:1 (≥ 3:1 requis pour les composants d'interface) |
| `focus-ring` | `#1D4ED8` | `#60A5FA` | 6,3:1 · 6,5:1 (≥ 3:1 requis) |
| `on-status` (texte sur aplat d'état) | `#FFFFFF` | `#0B1220` | ≥ 5,0:1 · ≥ 6,8:1 |
| `border-subtle` | `#CBD5E1` | `#334155` | 1,4:1 · 1,6:1 : **séparateurs décoratifs uniquement**, jamais seuls pour délimiter un champ |

**Règle de lecture du tableau :** chaque ratio est le **minimum** des contrastes mesurés sur `bg` et sur `surface` du même thème (le fond le plus défavorable fait foi). Toutes les paires texte/fond dépassent 4,5:1 (AA) ; les ratios ont été calculés, pas estimés, et seront revérifiés automatiquement (axe-core) sur les écrans réels.

**Règles d'usage :**
- en sombre, tout texte de couleur primaire utilise `#60A5FA` : `#3B82F6` n'offre que 4,52:1 sur `surface`, sans marge ;
- les badges d'état en aplat utilisent `on-status` : en sombre, un texte blanc sur un aplat d'état échoue (1,7 à 2,8:1) ;
- aucune opacité réduite sur du texte ou une bordure de champ : les marges de `border-input` (4,5:1) et des couleurs d'état claires (4,8:1 sur `bg`) ne le permettent pas ;
- les états survol, pressé, désactivé et sélection (nœud, arête, ligne de tableau) seront définis comme jetons au début du prototype, avec la même vérification de contraste ; une sélection ne repose jamais sur la seule couleur (bordure ou marqueur en plus).

**Palette de séries pour les graphiques :** 6 teintes distinguables par des daltoniens (deutéranopie, protanopie), validées avec un outil de simulation au moment de l'implémentation ; chacune atteint au moins 3:1 face au fond du graphique (SC 1.4.11), dans les deux thèmes. Les courbes se distinguent aussi par le tracé (plein, tirets) et par des marqueurs, pas seulement par la couleur.

### 4.3 Typographie
- **Interface :** Inter (ou IBM Plex Sans), tailles 12 / 14 / 16 / 20 / 24 / 32 px, base 14 px dans les écrans outils et 16 px dans les contenus.
- **Valeurs numériques :** `font-variant-numeric: tabular-nums` ; IBM Plex Mono pour les équations en ligne, les journaux et les identifiants.
- **Équations :** rendu KaTeX avec `output: "htmlAndMathml"`, y compris en rendu serveur (l'option `"html"` supprime le MathML lu par les lecteurs d'écran) ; la source LaTeX reste copiable. Les équations « en ligne » passent aussi par KaTeX, pas par du texte en police mono.

### 4.4 Espacements, formes, mouvement
- Grille de 4 px ; rayons de 6 px (contrôles) et 10 px (panneaux).
- Ombres minimales : la séparation passe par les surfaces et les bordures.
- Animations de 150–200 ms, désactivées si `prefers-reduced-motion`.

### 4.5 Composants de base (shadcn/ui + spécifiques)
- **Génériques :** bouton, champ, select, combobox, onglets, dialogue, tiroir, toast, tableau de données (tri, pagination côté serveur), badge d'état, menu de commandes ⌘K.
- **Spécifiques au domaine :**
  - `QuantityInput` : valeur + unité convertible, bornes, message d'erreur explicite ;
  - `EquationBlock` ;
  - `AssumptionList` ;
  - `SolverStatus` ;
  - `DomainWarning` ;
  - `RunStatusBadge` : toujours icône + libellé ;
  - `ScenarioDiffTable` : écarts affichés avec signe et flèche (`+12,4 % ▲`), la couleur n'est qu'un renfort ;
  - `DemoDataBadge` : étiquette obligatoire sur toute donnée de démonstration.

### 4.6 Accessibilité (WCAG 2.2 AA visé)

Règles intégrées après l'audit de la spécification du 2026-12-19. Le Studio est traité au §3.

- **Focus (SC 2.4.7, 2.4.11) :** `outline: 2px solid var(--focus-ring); outline-offset: 2px;` sur tout élément interactif. `scroll-padding-top` et `scroll-padding-bottom` égaux aux hauteurs de l'en-tête et de la console, pour qu'un élément focalisé ne soit jamais masqué. Le panneau du copilote **pousse** la mise en page au lieu de la recouvrir. Les toasts ne recouvrent pas la zone de focus.
- **Couleur (SC 1.4.1) :** tout état est porté par une icône **et** un libellé texte ; la couleur est redondante.
- **Cibles (SC 2.5.8) :** ≥ 24×24 px partout, 44 px sur mobile. Les poignées de connexion du canevas, plus petites, sont admises parce que le menu « Connecter à… » offre un équivalent.
- **Messages d'état (SC 4.1.3) :** console de validation et `SolverStatus` en `role="status"` ; échec d'un run en `role="alert"`. Le copilote est en `aria-busy="true"` pendant le streaming ; la réponse est annoncée une seule fois, complète, jamais jeton par jeton. Un toast qui contient une action ne se ferme pas tout seul ; les autres restent ≥ 10 s et se mettent en pause au survol ou au focus.
- **Formulaires (SC 3.3.1, 3.3.2, 3.3.7) :** libellés explicites, erreurs reliées au champ (`aria-describedby`). La validation instantanée ne déplace jamais le focus et ne s'annonce qu'à la sortie du champ, pas à chaque frappe. Les formulaires longs affichent à la soumission un récapitulatif d'erreurs focusable. Aucune ressaisie : le secteur et les unités de l'onboarding préremplissent le projet ; un nouveau scénario hérite des paramètres du scénario d'origine.
- **Authentification (SC 3.3.8, 1.3.5) :** `autocomplete="email"`, `"current-password"`, `"new-password"`, `"one-time-code"` ; collage jamais bloqué ; code TOTP dans **un seul** champ ; bouton afficher/masquer le mot de passe ; aucun CAPTCHA à résoudre (au besoin, une protection non interactive) ; lien de vérification d'e-mail utilisable sans recopier de code.
- **Graphiques (SC 1.1.1, 1.4.13, 2.1.1) :** chaque graphique a un **tableau de données équivalent** accessible, relié par `aria-describedby` ; option `aria: { enabled: true }` d'ECharts ; infobulles fermables par `Échap` et persistantes au survol.
- **Contenus mis à jour (SC 2.2.2) :** pas de défilement automatique ; l'activité et la progression des runs se mettent à jour sans déplacer le focus.
- **Raccourcis (SC 2.1.4) :** ⌘K / `Ctrl+K` n'interceptent la touche que dans l'application. Tout raccourci d'une seule touche n'agit que quand le canevas ou l'élément concerné a le focus.
- **Langue (SC 3.1.1, 3.1.2) :** `<html lang>` suit la langue du profil ; `lang="en"` sur les contenus restés en anglais (journaux du solveur, termes non traduits) ; langue déclarée aussi dans le PDF.
- **Rapport PDF :** PDF balisé (PDF/UA), avec langue, structure de titres, texte alternatif sur les graphiques et tableaux de données équivalents ; vérifié avec PAC.
- **Vérification :** tests axe-core dans Playwright sur chaque page du parcours (0 violation « serious » ou « critical ») ; audit manuel au clavier et au lecteur d'écran (NVDA + Firefox) avant la sortie du MVP ; nouvel audit d'accessibilité dès les premiers écrans du prototype.

### 4.7 Ton et contenus
- Phrases courtes et techniques, sans superlatif marketing dans l'application.
- Messages d'erreur sous la forme « ce qui s'est passé + quoi faire » (ex. « Le solveur n'a pas convergé après 10 000 pas. Réduisez l'horizon ou passez à la méthode BDF. »).
