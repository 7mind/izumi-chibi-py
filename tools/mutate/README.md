# Mutants

A fixed list of single changes to the library, each of which the tests must notice, and the
command that checks it.

    uv run python -m tools.mutate                 # all mutants
    uv run python -m tools.mutate --run verify    # the mutants whose name contains "verify"
    uv run python -m tools.mutate --jobs 8        # at most 8 mutants at a time

The command ends with `N mutants: N killed, 0 survived, 0 invalid` and the exit code 0, or with
the exit code 1.

## What a run does

1. It checks that the fragment of every selected mutant occurs exactly once in its file. If the
   code has moved on, nothing is run and every mutant that does not apply is listed.
2. It copies `src`, `tests` and `pyproject.toml` to a temporary directory, once per process. The
   working tree is never changed. The tests of a copy import the sources of that copy.
3. It runs the tests without any mutant. They must pass: otherwise a failing test says nothing.
4. It applies one mutant at a time to a copy, runs the targets of the mutant with
   `pytest -x -q -p no:cacheprovider`, and restores the file. Mutants run in parallel, by default
   as many as the process has processors.

| Result | Meaning |
| --- | --- |
| `killed` | a test failed |
| `SURVIVED` | every test passed: a test is missing, or the mutant is equivalent and does not belong on the list |
| `INVALID` | the mutated code does not compile or import, the tests could not be collected, or the run took more than five minutes |

## The list

`mutants.py` holds the list. A mutant is a name, a file, a fragment that occurs exactly once in
that file, its replacement, and the targets of pytest that must fail with it.

- A mutant changes behaviour that a specification states. A change that only costs time, or that
  no caller can observe, is equivalent and is not listed.
- The name says what the mutated library does, as a sentence that is wrong about the real one:
  `sets: a contradicted element stays a member`.
- A fragment is whole lines with their indentation, so that formatting elsewhere does not touch it.
- A mutant that survives is a missing test. The test goes to `tests/mutants_found/test_<area>.py`,
  and that file is among the targets of the area.

When code changes so that a fragment no longer occurs exactly once, the run stops at step 1:
rewrite the fragment, or remove the mutant if the behaviour is gone.
