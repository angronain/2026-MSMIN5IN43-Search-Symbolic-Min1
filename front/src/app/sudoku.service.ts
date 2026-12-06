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

@Injectable({ providedIn: 'root' })
export class SudokuService {
  private http = inject(HttpClient);

  chargerPartie(niveau: string) {
    // URL et paramètres à remplacer par ceux du back
    return this.http
      .get<ReponseBack>('/api/puzzles', { params: { target: niveau, count: 1 } })
      .pipe(
        map((reponse) => {
          const p = reponse.puzzles[0];
          return {
            difficulte: p.difficulty.name,
            grille: p.puzzle_rows,
            solution: p.solution_rows,
          } as Partie;
        }),
      );
  }
}