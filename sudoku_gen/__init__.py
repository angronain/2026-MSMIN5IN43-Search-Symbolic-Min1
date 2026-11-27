"""Certified Sudoku generator: SAT-proved uniqueness and calibrated difficulty.

Public entry points:
    Geometry, Grid            -- grid model (any n = box_rows * box_cols)
    SudokuSAT, count_solutions -- SAT encoding + uniqueness via blocking clauses
    generate                  -- full pipeline (synthesis -> guided removal -> grading)
    rate                      -- human-technique difficulty rating
"""

from .grid import Geometry, Grid, DIFFICULTY_NAMES

__all__ = ["Geometry", "Grid", "DIFFICULTY_NAMES"]
__version__ = "0.1.0"
