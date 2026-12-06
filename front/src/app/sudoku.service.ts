import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { map } from 'rxjs';

// Format utilisé par l'appli (inchangé)
export interface Partie {
  difficulte: string;
  grille: number[][]; // 0 = case vide
  solution: number[][];
}

// Format envoyé par le back (seulement les champs utilisés)
interface ReponseBack {
  count: number;
  puzzles: {
    puzzle_rows: number[][];
    solution_rows: number[][];
    difficulty: { name: string };
  }[];
}

// Noms de niveau renvoyés par le back -> libellés affichés
const LIBELLES: Record<string, string> = {
  easy: 'Facile',
  medium: 'Moyen',
  hard: 'Difficile',
  expert: 'Expert',
  master: 'Très difficile',
};

@Injectable({ providedIn: 'root' })
export class SudokuService {
  private http = inject(HttpClient);

  chargerPartie(niveau: string) {
    // Back : GET /api/generate (FastAPI, sudoku_gen/api.py).
    // niveau = easy | medium | hard | expert | master
    return this.http
      .get<ReponseBack>('/api/generate', { params: { difficulty: niveau, count: 1 } })
      .pipe(
        map((reponse) => {
          const p = reponse.puzzles[0];
          return {
            difficulte: LIBELLES[p.difficulty.name] ?? p.difficulty.name,
            grille: p.puzzle_rows,
            solution: p.solution_rows,
          } as Partie;
        }),
      );
  }
}