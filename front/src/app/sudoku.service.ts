import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';

export interface Partie {
  difficulte: string;
  grille: number[][]; // 0 = case vide
  solution: number[][];
}

@Injectable({ providedIn: 'root' })
export class SudokuService {
  private http = inject(HttpClient);

  // Remplacer par l'URL du back
  chargerPartie(niveau: string) {
    return this.http.get<Partie>(`${niveau}.json`);
  }
}
