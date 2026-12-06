import { Component, inject, signal } from '@angular/core';
import { Partie, SudokuService } from './sudoku.service';

@Component({
  selector: 'app-root',
  templateUrl: './app.html',
  styleUrl: './app.css',
})
export class App {
  partie = signal<Partie | null>(null);
  grille = signal<number[][]>([]);
  solutionVisible = signal(false);
  message = signal('');

  private service = inject(SudokuService);
  niveau = signal('facile');

  constructor() {
    this.nouvellePartie();
  }

  nouvellePartie() {
    this.service.chargerPartie(this.niveau()).subscribe({
      next: (partie) => {
        this.partie.set(partie);
        this.effacer();
      },
      error: () => this.message.set('Impossible de charger la partie.'),
    });
  }

  choisirNiveau(event: Event) {
    this.niveau.set((event.target as HTMLSelectElement).value);
  }

  saisir(ligne: number, col: number, event: Event) {
    const input = event.target as HTMLInputElement;
    const valeur = Number(input.value.replace(/[^1-9]/g, '').slice(-1)); // 0 si vide
    this.message.set('');

    if (valeur && !this.peutPlacer(ligne, col, valeur)) {
      this.message.set(`Le ${valeur} est déjà dans la ligne, la colonne ou le carré.`);
    } else {
      this.grille.update((g) =>
        g.map((r, l) => r.map((v, c) => (l === ligne && c === col ? valeur : v))),
      );
    }
    input.value = String(this.grille()[ligne][col] || '');
  }

  peutPlacer(ligne: number, col: number, valeur: number): boolean {
    return this.grille().every((r, l) =>
      r.every((v, c) => {
        const memeCase = l === ligne && c === col;
        const memeCarre =
          Math.floor(l / 3) === Math.floor(ligne / 3) &&
          Math.floor(c / 3) === Math.floor(col / 3);
        return memeCase || v !== valeur || !(l === ligne || c === col || memeCarre);
      }),
    );
  }

  basculerSolution() {
    this.solutionVisible.update((v) => !v);
    this.message.set('');
  }

  // Revient à la grille de départ
  effacer() {
    this.grille.set(this.partie()!.grille.map((r) => [...r]));
    this.solutionVisible.set(false);
    this.message.set('');
  }
}
