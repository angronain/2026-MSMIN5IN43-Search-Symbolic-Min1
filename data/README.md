# Données

Le projet n'utilise **aucun jeu de données externe** : toutes les grilles sont **synthétiques**, produites par le générateur lui-même à partir de graines fixes. Rien n'est téléchargé, donc il n'y a pas de script de téléchargement ni de licence de données à respecter.

| Fichier | Contenu | Comment le recréer |
|---|---|---|
| `benchmark_results/results.csv` | 100 grilles 9×9 (20 par niveau, graines 2026 à 2125) et toutes leurs mesures | `./run.sh bench` |
| `benchmark_results/puzzles.txt` | les mêmes grilles, une par ligne | `./run.sh bench` |
| `benchmark_results/summary.json` | statistiques par niveau | `./run.sh bench` |
| `benchmark_results/comparison.csv` / `.json` | 300 grilles : baseline, ablation et notre générateur | `./run.sh compare` |
| `benchmark_results/*.png` | figures matplotlib | les deux commandes ci-dessus |

Les tests (`tests/`) utilisent en plus deux grilles d'exemple très répandues (la grille de l'article Wikipédia « Sudoku » et la grille « la plus difficile » d'A. Inkala), écrites en clair dans le code.
