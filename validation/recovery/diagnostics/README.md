# Unscored diagnostics

These are selected records from separate local diagnostic runs against the old pairs. The original scored archive stays unchanged. Report hashes identify the full local diagnostic files. The excerpts here contain the relevant phase errors, counts and rule outcomes.

* The instrumented decoder rejected repeated ordinary calls on all three sides for each of the seven incomplete pairs. See diagnostic-r1.json.
* After distinguishing native child reports, all ten pairs produced B/H/X evidence. Two slice comparisons remained incomplete because a string constructed from an iterator includes its process address. See diagnostic-r2.json and the initial mi.py and ss.py probes.
* The separate slice.py control classifies strings longer than two characters explicitly. It cannot convert an incorrect length to a correct result. Comparison alone ran twice per side using the project limits and the previous immutable images. Default sandbox memory was insufficient in the initial setup attempt. The three mi*.json files are rule classifications, not combined PR verdicts.
* Both images ran a synthetic plain test, parametrized native children and nested unittest contexts. Each returned the deliberate pytest exit 1 with four parents, ten outcomes and the same second-child assertion identity. No historical PR is scored twice.
