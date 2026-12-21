# 07 | Maquettes conceptuelles des écrans principaux

> Livrable 7. Maquettes fil de fer pour valider l'organisation, pas le style. Le design system existant (clair et sombre, testé avec axe-core) est conservé. Toutes les chaînes existent en français et en anglais dès la première version.

## 1. Espace de travail d'une étude (écran central)

Trois zones redimensionnables. L'utilisateur peut masquer la conversation et travailler uniquement en mode graphique, ou l'inverse.

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ ◀ Projets / Moule PE / Refroidissement pièce   v7 ▾   ● Exploratoire   [Lancer ▸ 12 cr.] │
├──────────────────────┬──────────────────────────────────────────┬────────────────────────┤
│ ARBRE DU MODÈLE      │ VUE                                       │ COPILOTE               │
│ ▾ 0 Problème         │  [Géométrie] [Maillage] [Résultats]       │                        │
│     Hypothèses (4) ⚠ │                                           │ Vous : je veux le      │
│ ▾ 1 Paramètres       │      ┌──────────────────────────┐         │ temps pour que le cœur │
│ ▾ 2 Géométrie        │      │  moule acier             │         │ atteigne 80 °C…        │
│     Domaines (2)     │      │   ○   ○   ○  canaux      │         │                        │
│     Frontières (5)   │      │  ▓▓▓▓▓▓▓▓▓▓▓▓ pièce PE   │         │ IA : il me manque 3    │
│ ▾ 3 Matériaux        │      │   ○   ○   ○              │         │ données :              │
│     Pièce: PE-HD v3  │      └──────────────────────────┘         │ ☐ épaisseur pièce (mm) │
│     Moule: (vide) ⚠  │                                           │ ☐ nuance de l'acier    │
│ ▾ 4 Physiques        │                                           │ ☐ h eau/canal          │
│     Chaleur          │                                           │   [Je ne sais pas :    │
│ ▸ 5 Maillage         │                                           │    proposer une        │
│ ▸ 6 Études           │                                           │    hypothèse]          │
│ ▸ 7 Résultats        │                                           │                        │
│ ▸ 8 Dossier          ├──────────────────────────────────────────┤                        │
│                      │ PROPRIÉTÉS : Convection, canaux           │ ┌────────────────────┐ │
│                      │ h  [ 2000 ] W/(m²·K)  source: hypothèse ▾ │ │ Écrire…            │ │
│                      │ T∞ [   40 ] °C        source: utilisateur │ └────────────────────┘ │
└──────────────────────┴──────────────────────────────────────────┴────────────────────────┘
```

Points clés :
- Chaque valeur affiche sa **source** (utilisateur, base de matériaux, hypothèse, illustrative). Une hypothèse est colorée différemment.
- Les **⚠** de l'arbre signalent ce qui bloque le lancement (hypothèse non validée, matériau manquant).
- Le **statut de confiance** est toujours visible en haut.
- Le bouton **Lancer** affiche le coût estimé en crédits.
- Quand l'IA modifie la spec, le nœud modifié est mis en évidence et l'action est annulable.

## 2. Validation des hypothèses et pré-analyse

Apparaît à la fin de l'étape « Poser ». C'est le moment où l'ingénieur garde le contrôle scientifique.

```
┌────────────────────────────────────────────────────────────────────────────┐
│ Pré-analyse                                                                │
│  Biot (pièce)    = 3,0   → gradients internes importants : modèle 1D/2D    │
│  Fourier à 30 s  = 0,9   → la chaleur a traversé l'épaisseur               │
│  Temps caract.   ≈ 11 s  (e²/α)                                            │
│                                                                            │
│ Hypothèses proposées                                    Valider  Rejeter   │
│  H1 Propriétés du PE constantes entre 230 et 50 °C        ( ✓ )   (   )    │
│     ↳ Simplification : néglige la cristallisation (cp apparent possible)   │
│  H2 Contact parfait pièce/moule                           (   )   (   )    │
│     ↳ Le cours (§12.3.4) note un décollement réel : résistance de contact  │
│  H3 Réduction en 2D (pièce longue)                         (   )   (   )   │
│                                                                            │
│                 [Tout valider]   [Valider la sélection et continuer ▸]     │
└────────────────────────────────────────────────────────────────────────────┘
```

(Les nombres ci-dessus illustrent la mise en page ; ce ne sont pas des résultats.)

## 3. Résultats

```
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ Run #42  ✓ convergé   ● Résolution vérifiée (ordre observé 2,0)   moteur fem-skfem 0.3│
├──────────────────────────────────────────────┬───────────────────────────────────────┤
│ Carte T (°C) à t = [====|=====] 10 s  ▶       │ Sonde : centre de la pièce            │
│ ┌──────────────────────────────────────────┐  │  T │╲                                 │
│ │  champ coloré + coupe x = 40 mm          │  │    │  ╲___                            │
│ └──────────────────────────────────────────┘  │    │      ╲____ 80 °C ── atteint à t* │
│ [Coupe] [Isolignes] [Maillage] [Déformée]     │    └────────────────── t              │
│                                               │  [Tableau équivalent] [CSV] [VTK]     │
├──────────────────────────────────────────────┴───────────────────────────────────────┤
│ Diagnostics : 1 avertissement : h (canaux) est une hypothèse ; t* varie de ±x % si   │
│ h varie de ±50 % (lancer l'étude de sensibilité ▸)                                    │
│ Copilote : « Le refroidissement est limité par la conduction dans le PE, pas par… »   │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

Toute courbe a un **tableau équivalent** (accessibilité, déjà en place) et des unités sur chaque axe.

## 4. Base de matériaux

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ Matériaux  [Publique] [Mon organisation]   Rechercher : PE-HD       [+ Créer]│
├─────────────────────────────────────────────────────────────────────────────┤
│ PE-HD (générique)  v3                         Statut : publiée               │
│  Propriété          Valeur / loi        Unité      Validité      Source      │
│  ρ                  950                 kg/m³      20–80 °C      [réf. 12]   │
│  k                  0,40 ± 0,05         W/(m·K)    20–120 °C     [réf. 7]    │
│  cp(T)              table (14 points)   J/(kg·K)   20–230 °C     [réf. 7]    │
│  D antioxydant      loi d'Arrhenius     m²/s       40–100 °C     mes. client │
│  Transitions        Tf ≈ 130 °C                                   [réf. 12]  │
│ Historique des versions ▸     Utilisée dans 14 études ▸                      │
└─────────────────────────────────────────────────────────────────────────────┘
```

(Valeurs d'exemple pour la maquette ; les références [réf. n] sont des emplacements, pas des sources réelles.)

## 5. Comparaison de scénarios et balayage

Reprend l'écran de comparaison existant (écarts signés, courbes superposées) et ajoute : tableau des paramètres qui diffèrent, graphe « critère en fonction du paramètre balayé », export.

## 6. Éditeur de flowsheet (phase 4)

```
┌──────────────────────────────────────────────────────────────────────┐
│ Palette        │   [Alim.]──S1──▶[Mélangeur]──S3──▶[Réacteur]──S4──▶ │
│  Pompe         │                    ▲                  │             │
│  Échangeur     │   [Recycle]◀──S6───┴────[Séparateur]◀─┘             │
│  Réacteur      │                                                     │
│  Colonne       │   Courant S4 : 350 K, 2 bar, 1,2 kg/s   ✓ bilan fermé│
└──────────────────────────────────────────────────────────────────────┘
```

## 7. Navigation générale

Barre latérale existante (`AppShell`) : Projets · Matériaux · Bibliothèque de modèles · Données (mesures) · Organisation · Crédits et facturation · Aide. Sélecteur de langue FR / EN dans le profil.
