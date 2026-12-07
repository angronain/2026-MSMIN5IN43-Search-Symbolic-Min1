"""Certified Sudoku generator: SAT-proved uniqueness and calibrated difficulty.

Public entry points:
    Geometry, Grid            -- grid model (any n = box_rows * box_cols)
    SudokuSAT, count_solutions -- SAT encoding + uniqueness via blocking clauses
    generate                  -- full pipeline (synthesis -> guided removal -> grading)
    rate                      -- human-technique difficulty rating
"""

from .generator import (SYMMETRIES, GeneratedPuzzle, Generator, GeneratorConfig,
                        generate)
from .grid import DIFFICULTY_NAMES, Geometry, Grid
from .human import rate
from .sat import UniquenessOracle, certify, count_solutions, solve

__all__ = [
    "DIFFICULTY_NAMES", "SYMMETRIES", "Geometry", "Grid",
    "Generator", "GeneratorConfig", "GeneratedPuzzle", "generate",
    "rate", "solve", "count_solutions", "certify", "UniquenessOracle",
]
__version__ = "0.1.0"
