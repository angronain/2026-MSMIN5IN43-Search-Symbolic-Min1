# CineDoku — B3 : générateur de grilles de Sudoku à solution unique

Générateur **certifié** de grilles de Sudoku : chaque grille a **une seule solution, prouvée par SAT** à chaque retrait de case. Elle est notée sur **5 niveaux** (facile → très difficile) par un solveur de référence à techniques humaines, et jouable dans une **application web**.

![Résultats du banc d'essai](benchmark_results/difficulty_distribution.png)

## Groupe

| Membre (GitHub) | Contribution principale |
|---|---|
| [@atomic-crafter](https://github.com/atomic-crafter) | **Back** : encodeur SAT et preuves d'unicité, générateur (retrait guidé, symétries, calibration), solveur de référence à techniques humaines, API FastAPI, banc d'essai, baseline, vérificateur indépendant, notebook, intégration et lanceur `run.sh` |
| [@Daphneej91](https://github.com/Daphneej91) | **Solveur** : solveur exact par retour arrière (MRV sur bitmasks, [sudoku_gen/solveur.py](sudoku_gen/solveur.py)). Il sert de second avis indépendant pour l'unicité, de mesure « temps de résolution » de la difficulté et de référence dans les tests. |
| [@PaulineChallenge](https://github.com/PaulineChallenge) | **Front** : application Angular ([front/](front)) pour choisir un niveau, recevoir une grille de l'API, la jouer avec vérification des saisies et afficher la solution |

## Sujet

- **Identifiant du catalogue :** B3 — Générateur de grilles à solution unique : synthèse, preuve, calibration (difficulté 4/5).
- **Problématique :** résoudre un Sudoku est facile pour une machine ; en **construire** un bon est plus dur. La grille doit avoir une solution unique (sinon le joueur doit deviner), viser un niveau de difficulté donné, et éventuellement respecter une symétrie. Comment générer de telles grilles avec une **preuve** d'unicité et une difficulté **mesurée** plutôt que supposée ?
- **MVP :** `./run.sh` ouvre une page web. On choisit un niveau, on clique sur « Nouvelle partie », et en moins d'une seconde on reçoit une grille neuve, unique et prouvée, notée au niveau demandé. La même fonction est disponible en ligne de commande et par une API HTTP documentée.

### Ce que demande le sujet et où c'est fait

| Objectif du sujet | Réalisation |
|---|---|
| Encodeur SAT du puzzle et de la contrainte d'unicité (clause de blocage itérée) | [sudoku_gen/sat.py](sudoku_gen/sat.py) : encodage étendu de Simonis (2005) ; unicité ⇔ UNSAT(*P* ∧ ¬*S*) ; énumération par clauses de blocage itérées |
| Grille pleine puis retrait guidé, avec preuve d'unicité à chaque retrait | [sudoku_gen/generator.py](sudoku_gen/generator.py) : un appel SAT incrémental par retrait ; le retrait n'est gardé que si l'appel est UNSAT |
| Calibration par un solveur de référence (techniques humaines ou temps de résolution) | les deux : [sudoku_gen/human.py](sudoku_gen/human.py) (14 techniques, 5 niveaux) et le backtracking de Daphnée (nœuds, temps) |
| Banc d'essai sur 100 grilles, distribution avec matplotlib | [sudoku_gen/bench.py](sudoku_gen/bench.py), résultats dans [benchmark_results/](benchmark_results) |

### Attendus transverses du cours

| Attendu | Où le trouver |
|---|---|
| MVP réellement fonctionnel | `./run.sh` (application web + API), section [Utilisation](#utilisation) |
| Résultats mesurés | [Résultats](#résultats-et-évaluation), [notebooks/analyse.ipynb](notebooks/analyse.ipynb) |
| Comparaison à une baseline simple | [sudoku_gen/baseline.py](sudoku_gen/baseline.py), `./run.sh compare` |
| Vérificateur indépendant | [sudoku_gen/verifier.py](sudoku_gen/verifier.py) (n'importe rien du générateur), `./run.sh verify` |
| Analyse des échecs et des limites | [Limites](#limites-et-plan-b), section 4 du notebook |
| Tests reproductibles | 115 tests `pytest`, graines fixes, `./run.sh test` |
| Contribution visible de chaque membre | tableau ci-dessus, historique Git (branches `solveur` et `front` fusionnées) |

## Architecture

```
                 ┌────────────────────────── sudoku_gen (Python) ──────────────────────────┐
 Angular front   │                                                                         │
 (Pauline)  ───► │  api.py (FastAPI)  ──►  generator.py ──► sat.py (python-sat, CaDiCaL)   │
  /api/generate  │  cli.py                  │    │          preuve d'unicité à chaque pas  │
                 │                          │    └────────► human.py  niveau + score       │
                 │                          └─────────────► backtracking.py ► solveur.py   │
                 │                                          (Daphnée) second avis          │
                 │  bench.py / baseline.py  ── mesures, comparaison, figures matplotlib     │
                 │  verifier.py             ── vérificateur indépendant (aucun import)     │
                 └─────────────────────────────────────────────────────────────────────────┘
```

Pipeline de génération d'une grille :

```
 grille pleine ──► retrait guidé (orbite par orbite) ──► notation ──► certification
 SAT + phases       à chaque pas : 1 appel SAT incrémental   solveur      nouveau solveur SAT
 aléatoires +       UNSAT(P ∧ ¬S) ⇒ unique ⇒ on garde         humain       + backtracking
 permutations       plafond : technique max ≤ niveau visé    niveau+score (+ preuve DRAT)
```

1. **Encodage SAT** ([sat.py](sudoku_gen/sat.py)). La variable `x(r,c,v)` signifie « la case (r,c) contient v ». On utilise l'encodage *étendu* (Simonis 2005) : « exactement un » par case et par couple (unité, valeur). La moitié redondante permet à la seule propagation unitaire de résoudre les grilles faciles. Les indices sont passés en **hypothèses** (*assumptions*), donc un seul solveur incrémental (CaDiCaL 1.9.5) sert toutes les requêtes.
2. **Unicité par clause de blocage.** Si *S* est la grille pleine d'origine, le puzzle *P* est unique ⇔ `CNF(P) ∧ ¬S` est **UNSAT**, avec `¬S = ⋁ ¬x(r,c,S[r][c])`.
   - `UniquenessOracle` charge la base + ¬*S* une seule fois ; chaque retrait coûte un `solve(assumptions=indices(P))`. UNSAT prouve l'unicité ; SAT fournit une seconde solution (contre-exemple) et le retrait est refusé.
   - `count_solutions` traite le cas général : résoudre, ajouter la clause de blocage du modèle, recommencer jusqu'à UNSAT.
   - `certify` revérifie la grille finale avec un nouveau solveur, peut produire une **réfutation DRAT** (Glucose 4) vérifiable par `drat-trim`, puis demande confirmation au solveur de Daphnée (n ≤ 9).
3. **Génération** ([generator.py](sudoku_gen/generator.py)). La grille pleine est obtenue par SAT avec des phases aléatoires, puis mélangée par des transformations qui préservent la validité. Les cases sont retirées par **orbites de symétrie** (8 symétries possibles), d'abord dans les unités les plus remplies. Un retrait est gardé si (a) l'oracle répond UNSAT et (b) la grille reste résoluble sans technique au-dessus du niveau visé. Si le résultat est trop facile, une recherche locale remet 1 ou 2 orbites et creuse ailleurs ; sinon, on essaie une nouvelle grille pleine.
4. **Notation** ([human.py](sudoku_gen/human.py)). Le solveur de référence applique toujours la technique **la plus simple** qui progresse, comme Sudoku Explainer ou HoDoKu. Le niveau est celui de la technique la plus dure utilisée ; le score est une somme pondérée de toutes les applications.

| Niveau | Technique la plus dure requise |
|---|---|
| 1 easy (Facile) | singleton caché |
| 2 medium (Moyen) | singleton nu |
| 3 hard (Difficile) | candidats verrouillés, paires nues et cachées |
| 4 expert (Expert) | triplets et quadruplets, X-wing, swordfish, XY-wing, XYZ-wing |
| 5 master (Très difficile) | aucune technique ne suffit : il faut au moins une supposition |

## Installation

Prérequis : **Python 3.10+** (testé avec 3.12) et **Node.js 20+** (testé avec 24) pour le front.

```bash
./run.sh setup
```

Cette commande crée `.venv`, installe les versions figées de [requirements.txt](requirements.txt), exécute `npm ci` dans `front/` (versions figées par `package-lock.json`) et construit le front. À la main :

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd front && npm ci && npx ng build && cd ..
```

Le projet n'utilise aucun service externe ni secret ; [.env.example](.env.example) ne liste que des réglages optionnels (ports).

## Utilisation

```bash
./run.sh              # application complète sur http://localhost:8000 (front + API)
./run.sh dev          # back :8000 + front Angular avec rechargement à chaud :4200
./run.sh api          # API seule, documentation interactive sur :8000/docs
./run.sh test         # tests
./run.sh bench        # banc d'essai de 100 grilles
./run.sh compare      # comparaison à la baseline (20 grilles par niveau et par méthode)
./run.sh verify       # vérificateur indépendant sur les 100 grilles du banc
```

En ligne de commande :

```bash
.venv/bin/python -m sudoku_gen generate -d expert -s rotational --seed 42
.venv/bin/python -m sudoku_gen generate --size 6 -d hard            # blocs 2x3
.venv/bin/python -m sudoku_gen generate --size 16 -d medium -f json # symboles 1-9A-G
.venv/bin/python -m sudoku_gen generate -d master --proof-dir proofs/  # DIMACS + preuve DRAT
.venv/bin/python -m sudoku_gen rate   "8..........36......7..9.2...5...7.......457.....1...3...1....68..85...1..9....4.."
.venv/bin/python -m sudoku_gen verify --file puzzles.txt
.venv/bin/python -m sudoku_gen.verifier PUZZLE SOLUTION              # vérificateur indépendant
```

```
# Puzzle 1/1  level=expert (4/5)  score=120  clues=28  hardest=xy_wing  symmetry=rotational
 . . 1 | 2 . 9 | 4 . .
 . . . | 3 . . | . 1 5
 7 . . | . . 1 | 9 . .
-------+-------+-------
 . 6 3 | . 1 . | . . .
 4 . . | . . . | . . 3
 . . . | . 5 . | 6 4 .
-------+-------+-------
 . . 7 | 1 . . | . . 8
 1 8 . | . . 7 | . . .
 . . 9 | 4 . 8 | 7 . .
```

### Paramètres de génération

| Option | Défaut | Rôle |
|---|---|---|
| `-d/--difficulty` | `medium` | `easy`, `medium`, `hard`, `expert`, `master` (ou `1` à `5`) |
| `--size` / `--box` | `9` / le plus carré | taille *n* (4, 6, 8, 9, 12, 16…) et forme des blocs `RxC` |
| `-s/--symmetry` | `none` | `rotational`, `rot90`, `horizontal`, `vertical`, `diagonal`, `antidiagonal`, `dihedral` |
| `-n/--count`, `--seed` | `1`, aléatoire | nombre de grilles ; graine pour la reproductibilité |
| `--strategy` | `balanced` | ordre de retrait guidé (`balanced`) ou aléatoire (`random`) |
| `--min-clues` / `--max-clues` | selon le niveau | bornes sur le nombre d'indices |
| `--max-attempts`, `--time-limit` | `200`, aucun | essais et temps maximum par grille |
| `--strict` | non | code de sortie 2 si le niveau n'est pas atteint |
| `--proof-dir` | aucun | écrit `puzzle_k.cnf` + `puzzle_k.drat` |
| `-f/--format` | `text` | `text`, `json`, `line` |

### API HTTP ([sudoku_gen/api.py](sudoku_gen/api.py))

Toutes les routes existent à la racine et sous `/api` (utilisé par le front). La documentation interactive est sur `/docs`.

| Route | Rôle |
|---|---|
| `GET /health` | état du service |
| `GET /options` | niveaux, symétries, tailles, limites |
| `GET` ou `POST /generate` | génère des grilles (`difficulty`, `size`, `box`, `symmetry`, `count` ≤ 20, `seed`, `strategy`, `min_clues`, `max_clues`, `time_limit` ≤ 30 s, `strict`, `include_solution`, `include_rows`) |
| `POST /verify` | preuve d'unicité SAT d'une grille fournie |
| `POST /rate` | niveau et score d'une grille fournie (422 si elle n'est pas unique) |

```bash
curl "localhost:8000/api/generate?difficulty=expert&symmetry=rotational&count=2"
```

Chaque grille est renvoyée en chaîne (`.` = case vide) et en tableau 2D (`0` = case vide), avec son niveau mesuré, son certificat d'unicité et sa solution. Un paramètre invalide renvoie 422.

## Tests

```bash
./run.sh test        # ou : .venv/bin/python -m pytest -q
```

Résultat actuel : **115 tests réussis en ~11 s**. Ils couvrent :

- **SAT vs backtracking** : comptages de solutions comparés au solveur de Daphnée (dont les 288 solutions de la grille 4×4 vide), et son solveur comparé à un mini-solveur naïf ;
- **chaque pas de génération** : rejouer le journal des retraits ; chaque retrait accepté est unique, chaque retrait refusé a bien ≥ 2 solutions, selon SAT *et* selon le backtracking ;
- **calibration** : chaque niveau atteint sa cible ; symétries respectées ; solveur humain sans erreur (aucune case fausse, aucun vrai candidat supprimé) ; tests unitaires de X-wing, XY-wing et paires ;
- **vérificateur indépendant** : il accepte les bonnes grilles et rejette les grilles à plusieurs solutions, sans solution, avec indices contradictoires, avec une solution fausse ou mal formées ; un test garantit qu'il n'importe rien du générateur ;
- **modes d'échec** : grille infaisable ou ambiguë non certifiée, contradiction détectée par le correcteur, limite de temps minuscule (la grille reste certifiée), paramètres invalides, même graine ⇒ même grille ;
- **baseline**, **banc d'essai**, **CLI** et **API** (dont erreurs 422 et CORS).

## Résultats et évaluation

Toutes les mesures sont **reproductibles** (graines fixes) et régénérées par [notebooks/analyse.ipynb](notebooks/analyse.ipynb), en ~1 min.

### Banc d'essai : 100 grilles 9×9 (20 par niveau, graines 2026 à 2125)

| Niveau | Indices (moy.) | Score médian | Nœuds backtracking (médiane) | Temps de génération médian | Temps max |
|---|---|---|---|---|---|
| easy | 36 | 45 | 46 | 0,03 s | 0,05 s |
| medium | 28 | 55 | 84 | 0,06 s | 0,27 s |
| hard | 23,6 | 78 | 422 | 0,08 s | 0,30 s |
| expert | 23,3 | 131 | 369 | 0,24 s | 0,83 s |
| master | 23,7 | 156 | 474 | 0,05 s | 0,24 s |

- **100/100 grilles uniques**, vérifiées quatre fois : par l'oracle SAT pendant la génération, par un nouveau solveur SAT, par le solveur de Daphnée, et par le **vérificateur indépendant**.
- **100/100 au niveau visé** (matrice de confusion diagonale, figure ci-dessus).
- Les deux mesures de difficulté du sujet concordent : le score de techniques humaines et l'effort du backtracking sont corrélés (**Spearman ρ = 0,73**), alors que le backtracking ignore tout des techniques.
- **≈ 15 s** pour les 100 grilles, certification comprise.

![effort](benchmark_results/solver_effort_vs_score.png)

### Comparaison à une baseline simple ([sudoku_gen/baseline.py](sudoku_gen/baseline.py))

Trois méthodes, mêmes niveaux visés, **mêmes graines**, toutes notées par **le même solveur de référence** et passées au vérificateur indépendant (20 grilles par niveau et par méthode) :

- **Baseline** (générateur « de tutoriel ») : grille pleine par backtracking aléatoire, retrait de cases au hasard, unicité par comptage avec le backtracking, difficulté = **nombre d'indices** (40/34/30/27/minimum) ;
- **Ablation** : notre preuve SAT à chaque pas, mais ordre de retrait aléatoire et sans boucle de calibration ;
- **Notre générateur** complet.

| Méthode | Uniques (vérificateur) | Au niveau visé | easy | medium | hard | expert | master | Temps médian | ms par test d'unicité |
|---|---|---|---|---|---|---|---|---|---|
| Baseline | 100/100 | **32/100** | 20 | 1 | 1 | 1 | 9 | 0,005 s | 0,086 (backtracking) |
| Ablation | 100/100 | 37/100 | 20 | 4 | 8 | 2 | 3 | 0,031 s | 0,037 (SAT) |
| **Notre générateur** | 100/100 | **100/100** | 20 | 20 | 20 | 20 | 20 | 0,057 s | 0,038 (SAT) |

![comparaison](benchmark_results/comparison.png)

**Interprétation.**

- Produire une grille unique est facile : les trois méthodes y arrivent. **La difficile, c'est la difficulté.**
- Le nombre d'indices est un mauvais indicateur : à nombre d'indices égal, la baseline produit aussi bien des grilles *easy* que *master* (par exemple, 14 des 20 grilles « hard » de la baseline sont en fait *easy*).
- L'ablation montre que la preuve SAT seule ne suffit pas : c'est le plafond de technique et la boucle de calibration qui permettent de viser un niveau.
- La baseline est plus rapide, car elle ne mesure ni ne certifie rien. Par test d'unicité, l'oracle SAT incrémental est **≈ 2× plus rapide** que le comptage par backtracking, et il fournit une preuve. Notre surcoût (≈ 50 ms par grille) vient de la calibration.

## Limites et plan B

Analyse détaillée : section 4 du [notebook](notebooks/analyse.ipynb).

- **Échecs internes de calibration.** 22 grilles sur 100 ont demandé plus d'un essai. *Expert* est le niveau le plus coûteux (1,65 essai en moyenne, jusqu'à 0,83 s) : la grille doit *exiger* une technique de niveau 4 *sans* nécessiter de supposition, une fenêtre étroite.
- **Petites grilles.** En 4×4, toute grille unique se résout avec des singletons : seul *easy* est atteignable. Le générateur rend la grille la plus proche (ou code 2 avec `--strict`) sans boucler indéfiniment. En 6×6, les 5 niveaux sont atteints.
- **Grandes grilles.** 12×12 et 16×16 fonctionnent (quelques secondes), mais la vérification croisée par backtracking est désactivée au-delà de 9×9 (explosion combinatoire) ; l'unicité y repose sur SAT seul (et sur la preuve DRAT si demandée). Les seuils n'y sont pas calibrés.
- **Le temps SAT ne discrimine pas les niveaux** : ≈ 4 ms pour toute grille 9×9, dominé par le chargement de l'encodage. La calibration repose donc sur les techniques humaines ; le backtracking sert de contrôle.
- **Correcteur incomplet.** Il ne connaît pas les chaînes (X-chains, AIC, forcing chains) : certaines grilles *master* pourraient être résolues sans supposition par un expert. Les seuils des niveaux sont un choix de conception, non calibré sur des joueurs.
- **Données synthétiques uniquement** : pas de comparaison à un corpus de grilles notées par des humains.
- **Plan B pour la démo.** Tout tourne en local, sans réseau ni service externe. Si le front ne se construit pas (Node absent), `./run.sh api` donne l'API et sa page `/docs`, et la CLI produit des grilles dans le terminal. Les résultats sont déjà dans `benchmark_results/` et dans le notebook exécuté.

## Répartition du travail

- **@atomic-crafter (back).** Tout le paquet `sudoku_gen` hors `solveur.py` : encodage SAT, oracle d'unicité, certification et preuves DRAT, générateur et calibration, solveur humain, API, banc d'essai, baseline, vérificateur, notebook, tests, `run.sh`. Il a aussi intégré le travail des deux autres membres.
- **@Daphneej91 (solveur).** Solveur par retour arrière sur la branche `solveur`, fusionné sans modification dans `sudoku_gen/solveur.py`. Il est appelé partout où il faut un avis indépendant de SAT : certification, mesure de difficulté du banc d'essai, référence des tests.
- **@PaulineChallenge (front).** Application Angular sur la branche `front` : choix du niveau, appel à `GET /api/generate`, saisie avec contrôle des conflits, effacement, affichage de la solution.
- **Collaboration.** Une branche par personne (`feature/sudoku-generator`, `solveur`, `front`), fusionnées dans `main` ; le format d'échange (grille en chaîne et en tableau JSON) a été fixé ensemble.
- **Usage d'un assistant de code.** Conformément à la charte du dépôt, nous déclarons qu'une partie du code, des tests et de la documentation du back a été écrite avec l'aide de **Claude Code** (Anthropic), puis relue, exécutée et vérifiée par le groupe.

## Licence et références

- Code du groupe : licence MIT, comme le dépôt du cours.
- Bibliothèques : [python-sat / PySAT](https://github.com/pysathq/pysat) (MIT ; embarque CaDiCaL et Glucose sous leurs propres licences libres), matplotlib (licence PSF), FastAPI (MIT), Uvicorn (BSD-3), pytest (MIT), Angular (MIT).
- Données : aucune ; toutes les grilles sont générées (voir [data/README.md](data/README.md)).
- Références :
  - H. Simonis, *Sudoku as a Constraint Problem*, CP Workshop on Modeling and Reformulating CSPs, 2005.
  - I. Lynce, J. Ouaknine, *Sudoku as a SAT Problem*, AIMATH, 2006.
  - Lin, *Sudoku generator using bitwise operations and fingering*, 2012.
  - N. Wetzler, M. Heule, W. Hunt, *DRAT-trim: Efficient Checking and Trimming Using Expressive Clausal Proofs*, SAT 2014.
  - Notebooks CoursIA : Z3-18-Sudoku-Modes, App-20-SudokuBenchmark-Python.

## Structure du dépôt

```
sudoku_gen/          code source (paquet Python) — tient lieu de src/
front/               application Angular
tests/               115 tests pytest
notebooks/           analyse.ipynb (exécuté, avec figures)
benchmark_results/   résultats du banc d'essai et de la comparaison
data/README.md       provenance des données (synthétiques)
slides/              présentation (PPTX + PDF)
run.sh               lanceur unique
```
