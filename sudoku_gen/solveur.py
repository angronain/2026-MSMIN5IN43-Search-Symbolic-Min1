"""
Solveur / compteur de solutions pour Sudoku de taille quelconque.
Une grille est définie par la taille d'un bloc : br lignes x bc colonnes.
Côté de la grille : N = br * bc.   Exemples : (2,2)->4x4, (2,3)->6x6, (3,3)->9x9, (4,4)->16x16
Grille : liste de N*N entiers, 0 = case vide, chiffres de 1 à N.
"""
from __future__ import annotations
 
 
class Geometrie:
    def __init__(self, row_in_bloc: int = 3, columns_in_bloc: int = 3):
        self.br, self.bc = row_in_bloc, columns_in_bloc
        self.N = N = row_in_bloc * columns_in_bloc #Nombre de case par coté dans la grille
        self.taille = N * N  # Nombre de case dans la grille
        self.FULL = ((1 << N) - 1) << 1          # Allume le bit correspondant au chiffre.
        self.ROW = [i // N for i in range(N * N)] # Contient les coordonées des cases.
        self.COL = [i % N for i in range(N * N)]
        self.BOX = [(i // (N * row_in_bloc)) * (N // columns_in_bloc) + (i % N) // columns_in_bloc for i in range(N * N)]
 
 
def count_solutions(grid, geo: Geometrie, limit: int = 2):
    """Retourne (nb_solutions, première_solution, nb_noeuds), arrêt dès `limit` solutions."""
    N, FULL, ROW, COL, BOX = geo.N, geo.FULL, geo.ROW, geo.COL, geo.BOX
    if len(grid) != geo.taille:
        raise ValueError(f"La grille doit avoir {geo.taille} cases.")
    
    # On crée 3 listes pour mémoriser les chiffres déjà présents :
    # - rows : les chiffres présents dans chaque ligne
    # - cols : les chiffres présents dans chaque colonne
    # - boxes : les chiffres présents dans chaque bloc
    # chaque case de ces listes contiendra un masque binaire
    rows, cols, boxes = [0] * N, [0] * N, [0] * N
    for index, case_value in enumerate(grid):
        if case_value != 0: 
            # On crée un masque binaire correspondant à la valeur de la case courante.
            b = 1 << case_value
            # On vérifie si le chiffre est déjà présent :
            # - dans la ligne de la case
            # - dans la colonne de la case
            # - dans le bloc de la case
            #
            # ROW[i] indique dans quelle ligne se trouve la case i.
            # COL[i] indique dans quelle colonne se trouve la case i.
            # BOX[i] indique dans quel bloc se trouve la case i.
            if rows[ROW[index]] & b or cols[COL[index]] & b or boxes[BOX[index]] & b:
                # Si l'une des trois conditions est vraie, cela signifie
                # que le chiffre est présent deux fois dans la même zone :
                return 0, None, 0   
            # Si le chiffre n'est pas déjà présent, on l'enregistre dans les 3 zones concernée.          
            rows[ROW[index]] |= b; cols[COL[index]] |= b; boxes[BOX[index]] |= b 
    grid_copy = list(grid)
    state = {"count_solution": 0, "first_solution": None, "nodes": 0}
 
    def search():
        state["nodes"] += 1
        best_case_to_fill, best_candidates_nbrs, free_nbrs = -1, 0, N + 1
        for index in range(geo.taille):
            if grid_copy[index] == 0:
                candidates = FULL & ~(rows[ROW[index]] | cols[COL[index]] | boxes[BOX[index]]) # chiffre non encore présent dans la zone
                nbrs_of_possibility = bin(candidates).count("1")
                if nbrs_of_possibility < free_nbrs:
                    best_case_to_fill, best_candidates_nbrs, free_nbrs = index, candidates, nbrs_of_possibility
                    if nbrs_of_possibility <= 1:
                        break
        if best_case_to_fill == -1: # IL n'y a pas/plus de case vide
            state["count_solution"] += 1
            if state["first_solution"] is None:
                state["first_solution"] = list(grid_copy)
            return state["count_solution"] >= limit
        if free_nbrs == 0:
            return False
        r, c, b = ROW[best_case_to_fill], COL[best_case_to_fill], BOX[best_case_to_fill]
        candidates = best_candidates_nbrs
        while candidates:
            bit = candidates & -candidates #On prend un candidat pour la case parmis ceux qu'on a trouvé
            candidates ^= bit # on retire ce chiffre de la liste des candidats possibles car on va tester pour ce chiffre
            grid_copy[best_case_to_fill] = bit.bit_length() - 1 # On le place temporairement dans la grille pour voir ce que ca donne avec ce chiffre a cet endroit.
            rows[r] |= bit; cols[c] |= bit; boxes[b] |= bit# On dit aussi aux zones que desormais ils possedent ce chiffre.
            stop = search() # On relance la recherche de case vide pour essayer de remplir ainsi toute la grille.
            rows[r] ^= bit; cols[c] ^= bit; boxes[b] ^= bit # On efface l'essai qui a été fait pour pouvoir essayer un autre chiffre (backtracking)
            grid_copy[best_case_to_fill] = 0
            if stop:
                return True
        return False
 
    search()
    return state["count_solution"], state["first_solution"], state["nodes"]
 
 
def is_unique(grid, geo: Geometrie) -> bool:
    return count_solutions(grid, geo, limit=2)[0] == 1
