# Original prototype

`mathSolver_original.py` is the single-file version this project started from,
kept for reference and diffing.

Its gesture recognition rules are preserved exactly in `src/core/gesture.py`;
what changed around them is structure, error handling, the interface, and the
replacement of `eval()` with an AST-whitelisted evaluator.
