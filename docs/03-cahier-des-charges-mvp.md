# 03 — Cahier des charges du MVP

> Livrable 4 · Statut : **proposition à valider**

## 1. Objectif du MVP

Démontrer, sur un périmètre scientifique **défini et documenté**, qu'un ingénieur peut :

1. créer un compte et une organisation ;
2. créer un projet et un jumeau numérique à partir d'un modèle de la bibliothèque ;
3. paramétrer, simuler et visualiser les résultats ;
4. comparer des scénarios ;
5. confronter la simulation à ses mesures importées ;
6. interroger un copilote qui s'appuie sur des résultats réels ;
7. produire un rapport PDF traçable.

**Ce que le MVP ne prétend pas être :** un simulateur certifié, un outil de CFD, un système de contrôle-commande, ni un outil validé pour des décisions GxP (BPF pharmaceutiques). Cette mention figure dans l'interface et dans chaque rapport.

## 2. Utilisateurs cibles du MVP

| Persona | Besoin principal |
|---|---|
| Ingénieur procédés (PME, bureau d'études) | Tester des conditions opératoires sans arrêter la ligne |
| Enseignant-chercheur / étudiant ingénieur | Modèles documentés, équations visibles, reproductibilité |
| Responsable R&D | Comparer des scénarios et produire des rapports |

## 3. Exigences fonctionnelles

Priorités : **P0** = indispensable au parcours, **P1** = attendu au MVP, **P2** = si le temps le permet.

### A. Comptes et organisations
| ID | Exigence | Prio |
|---|---|---|
| A1 | Inscription e-mail + mot de passe, vérification de l'e-mail | P0 |
| A2 | Connexion, déconnexion, sessions expirant (absolue 30 j, inactivité 7 j, à valider) | P0 |
| A3 | Mot de passe oublié : lien à usage unique, expirant en 30 min | P0 |
| A4 | Création d'une organisation à l'inscription ; l'utilisateur en est Owner | P0 |
| A5 | Profil : nom, langue (FR/EN), système d'unités préféré | P1 |
| A6 | Invitation de membres et attribution d'un rôle (Owner, Admin, Engineer, Analyst, Viewer) | P1 |
| A7 | MFA TOTP | P2 (P1 pour les offres pro) |

### B. Projets et Digital Twin Studio
| ID | Exigence | Prio |
|---|---|---|
| B1 | CRUD des projets (nom, secteur, description) ; secteur et unités préremplis depuis l'onboarding (SC 3.3.7) | P0 |
| B2 | Créer un jumeau depuis un modèle de la bibliothèque | P0 |
| B3 | Fiche du modèle : équations, hypothèses, domaine de validité, références | P0 |
| B4 | Panneau de paramètres : valeurs, unités, bornes, aide contextuelle, validation en direct | P0 |
| B5 | Éditeur de procédé (canevas) : placer des équipements, les connecter, propager les courants | P1 |
| B6 | Versions du jumeau : chaque sauvegarde fige une version immuable | P0 |
| B7 | Dupliquer un jumeau | P1 |

### C. Simulation
| ID | Exigence | Prio |
|---|---|---|
| C1 | Définir conditions initiales, paramètres, horizon et réglages du solveur (valeurs par défaut sûres) | P0 |
| C2 | Lancer un run asynchrone ; statuts *en file → en cours → terminé / échec / délai dépassé* | P0 |
| C3 | Page de résultat : courbes, tableau, unités, hypothèses, équations, statut de convergence, avertissements | P0 |
| C4 | Scénarios : variantes nommées d'un même jumeau | P0 |
| C5 | Comparaison de 2 à 4 runs (courbes superposées, tableau des écarts) | P0 |
| C6 | Étude paramétrique 1D (balayage d'un paramètre) | P1 |
| C7 | Export CSV et Excel des résultats | P0 |

### D. Données
| ID | Exigence | Prio |
|---|---|---|
| D1 | Import CSV / XLSX (taille ≤ 20 Mo, ≤ 1 M lignes au MVP) | P0 |
| D2 | Aperçu, détection du séparateur, de l'horodatage et des unités | P0 |
| D3 | Association colonnes → variables du modèle, avec conversion d'unités | P0 |
| D4 | Superposition mesures / simulation, avec métriques d'écart (RMSE, MAE, biais) | P0 |
| D5 | Signalement des valeurs manquantes et aberrantes : **signalées, jamais corrigées en silence** | P1 |
| D6 | Calibration de 1 à 3 paramètres par moindres carrés, avec intervalles de confiance et avertissement d'identifiabilité | P1 |

### E. Copilote IA
| ID | Exigence | Prio |
|---|---|---|
| E1 | Chat lié au contexte (projet, jumeau ou run ouvert) | P1 |
| E2 | Expliquer un modèle, ses paramètres et ses limites, à partir de la fiche réelle | P1 |
| E3 | Préparer un scénario en brouillon ; l'exécution demande une confirmation par bouton | P1 |
| E4 | Interpréter un run terminé en citant son identifiant | P1 |
| E5 | Refuser de fournir un chiffre sans run correspondant | P0 dès que E1 existe |

### F. Rapports
| ID | Exigence | Prio |
|---|---|---|
| F1 | Rapport PDF d'un run ou d'une comparaison : contexte, modèle et version, équations, paramètres, hypothèses, résultats, graphiques, limites, statut numérique, empreinte. PDF balisé (PDF/UA) : langue, titres, texte alternatif des graphiques, tableaux de données | P0 |
| F2 | Mention de non-certification et date de génération | P0 |

### G. Hors MVP (explicitement)
- Temps réel, MQTT et OPC UA.
- Jumeau d'usine (niveau 3).
- 3D générale (scènes d'équipements, d'usine). Seule exception au MVP : la vue 3D de M2, décrite plus bas.
- Optimisation multicritère.
- ML et modèles hybrides avancés.
- Équations saisies par l'utilisateur.
- Facturation Stripe (au MVP : quotas configurés manuellement par plan).
- SSO/SAML.
- Commentaires collaboratifs.

## 4. Bibliothèque initiale de modèles

Notation : unités SI internes, conversion pour l'affichage. Chaque modèle est livré avec ses tests de validation automatisés. **Aucun ne sera publié sans qu'ils passent.**

### M1 — Réservoir agité chauffé / refroidi (dynamique)

$$ m\,c_p\,\frac{dT}{dt} = \dot m_{in} c_p (T_{in}-T) + Q_{chauffe} - UA\,(T - T_{amb}) - Q_{froid} $$

- **Hypothèses :** mélange parfait, volume et propriétés constants, pas de changement de phase.
- **Validation :** avec des paramètres constants, la solution analytique est une exponentielle vers \(T_\infty\) ; tolérance relative de 1e-6. Le bilan d'énergie est fermé à chaque pas.
- **Domaine :** liquide entre point de fusion et point d'ébullition, contrôlé par des bornes.

### M2 — Échangeur thermique contre-courant (stationnaire, méthode ε-NTU)

$$ NTU = \frac{UA}{C_{min}},\quad C_r = \frac{C_{min}}{C_{max}},\quad \varepsilon = \frac{1-e^{-NTU(1-C_r)}}{1-C_r\,e^{-NTU(1-C_r)}} \;\;(C_r<1),\quad \varepsilon=\frac{NTU}{1+NTU}\;\;(C_r=1) $$

$$ Q = \varepsilon\,C_{min}\,(T_{h,in}-T_{c,in}) $$

- **Hypothèses :** \(U\) uniforme, pas de pertes, pas de changement de phase, \(c_p\) constants.
- **Profil axial** (chaud entrant en \(x=0\), froid en \(x=L\)) : bilans locaux \(C_h\,dT_h/dx = C_c\,dT_c/dx = -(UA/L)(T_h-T_c)\), d'où \(\Delta T(x)=\Delta T(0)\,e^{-kx}\) avec \(k=(UA/L)(1/C_h-1/C_c)\). Solution exacte, calculée sans débordement même quand l'échange est presque complet.
- **Validation (tests de `sim-core`) :**
  - formule \(\varepsilon\)-NTU comparée à la formule imprimée, valeurs connues (\(C_r=0\) : \(\varepsilon=1-e^{-NTU}\)) ;
  - test de la limite \(C_r \to 1\) (continuité numérique) ;
  - propriété (Hypothesis, 200 cas) : \(0\le\varepsilon\le1\), \(Q \le Q_{max}\), bilans \(C_h\Delta T_h = C_c\Delta T_c = Q\), extrémités du profil égales aux sorties \(\varepsilon\)-NTU ;
  - profil comparé à une intégration numérique indépendante (DOP853, écart < 10⁻⁸ K) ;
  - **reste à faire :** comparaison à un cas tabulé d'Incropera, cité précisément.
- **Vue 3D (dans le MVP) :** tube central (chaud) et enveloppe (froid) colorés par le profil calculé, échelle viridis commune avec légende chiffrée, curseur de position au clavier avec lecture des deux températures, description textuelle équivalente, repli si WebGL est absent. Représentation schématique, non à l'échelle.
- **Évolution :** co-courant et tubes-calandre.

### M3 — Réacteur parfaitement agité continu (CSTR), réaction A → B d'ordre 1

$$ \frac{dC_A}{dt} = \frac{F}{V}(C_{A0}-C_A) - k(T)\,C_A,\qquad k(T)=k_0\,e^{-E_a/(RT)} $$

- **MVP :** isotherme.
- **Option non isotherme (P2)**, avec bilan thermique :
$$ \rho c_p V \frac{dT}{dt} = F\rho c_p (T_0 - T) + (-\Delta H_r)\,k(T)\,C_A V - UA\,(T-T_c) $$
- **Validation :**
  - en régime stationnaire, \(C_A = C_{A0}/(1+k\tau)\) ;
  - conservation \(C_A + C_B = C_{A0}\) en régime établi.
- ⚠️ **Étude scientifique :** le cas non isotherme peut admettre **plusieurs états stationnaires et des instabilités**. L'interface devra le signaler et ne pas présenter un seul état comme « la » solution.

### M4 — Fermentation discontinue (batch), cinétique de Monod + Luedeking-Piret

$$ \mu = \mu_{max}\frac{S}{K_s+S},\quad \frac{dX}{dt}=\mu X,\quad \frac{dS}{dt}=-\frac{\mu X}{Y_{X/S}},\quad \frac{dP}{dt}=\alpha\,\mu X+\beta X $$

- **Hypothèses :** un seul substrat limitant, température et pH constants, pas d'inhibition, pas de mortalité cellulaire.
- **Validation :**
  - \(S \ge 0\) tout au long du calcul (événement d'arrêt) ;
  - bilan \(X - X_0 = Y_{X/S}(S_0 - S)\) vérifié à la tolérance du solveur ;
  - comparaison qualitative à un jeu publié (référence à choisir : Bailey & Ollis ou Doran).
- ⚠️ **Étude scientifique :**
  - les paramètres dépendent fortement de la souche et du milieu ;
  - les valeurs par défaut seront marquées « illustratives » ;
  - le modèle brassicole (glucose, maltose, maltotriose, éthanol, température) est une version ultérieure.

### M5 — Extrusion monovis, zone de pompage (modèle pédagogique réduit)

$$ Q = \tfrac12\,W H\,v_{bz}\,F_d - \frac{W H^3}{12\,\eta}\,\frac{\Delta P}{L}\,F_p,\qquad v_{bz} = \pi D N\cos\theta $$

- **Hypothèses :** fluide **newtonien**, isotherme, chenal non courbé, pas de fuite au-dessus des filets.
- **Sortie thermique :** estimation **adiabatique** de l'échauffement par dissipation visqueuse, présentée comme un ordre de grandeur.
- **Validation :**
  - \(Q\) proportionnel à \(N\) quand \(\Delta P = 0\) ;
  - débit nul au point de blocage ;
  - comparaison à un exemple résolu de Tadmor & Gogos ou Rauwendaal (à citer).
- ⚠️ **Étiquetage obligatoire :** « modèle réduit pédagogique — ne représente pas une simulation complète de vis ».
- **Étude scientifique :** les polymères réels sont rhéofluidifiants (loi puissance, Carreau) et non isothermes. Le modèle étendu exige une étude dédiée et des données matière.

## 5. Exigences non fonctionnelles

| Domaine | Exigence MVP |
|---|---|
| Performance | API p95 < 300 ms hors calcul ; run M1–M5 typique < 5 s en worker |
| Limites de calcul | Délai dur de 60 s par run au MVP ; mémoire 1 Go par job ; 3 runs simultanés par organisation |
| Disponibilité | 99,5 % visé, sans engagement contractuel au MVP |
| Sécurité | Contrôles OWASP ASVS niveau 2 ciblés (voir document 06), RLS active, journal d'audit |
| Accessibilité | WCAG 2.2 AA visé ; **toute** fonctionnalité utilisable au clavier (SC 2.1.1), Studio compris ; règles détaillées dans le document 05 §3 et §4.6 |
| Responsive | Dashboard, projets, résultats et rapports utilisables dès 360 px ; manipulation du schéma optimisée pour 1280 px et plus ; en dessous (tablette, mobile, zoom navigateur), le Studio reste éditable par la vue Liste et le panneau Propriétés (SC 1.4.10) |
| Internationalisation | FR + EN dès le départ (textes externalisés), unités SI et conversion impériale à l'affichage |
| Traçabilité | Tout run est immuable et rejouable : version du modèle, paramètres, version de `sim-core` et réglages du solveur |
| RGPD | Export et suppression de compte, registre des traitements, hébergement UE |

## 6. Critères d'acceptation du MVP

1. Le parcours de bout en bout (inscription → rapport PDF) passe en test Playwright sur Chrome, Firefox et un viewport mobile.
2. Les 5 modèles passent leurs tests de validation dans la CI.
3. Les tests d'isolation multi-tenant prouvent qu'un utilisateur de l'organisation A obtient 404 sur chaque ressource de B, endpoint par endpoint.
4. Le copilote ne produit aucun chiffre absent des runs (suite de tests de garde-fous).
5. Aucune vulnérabilité de sévérité haute ou critique ouverte dans les scans.
6. Aucune violation axe-core « serious » ou « critical » sur les pages du parcours, et un audit manuel au clavier et au lecteur d'écran (NVDA + Firefox) du parcours documenté, défauts résiduels listés.
