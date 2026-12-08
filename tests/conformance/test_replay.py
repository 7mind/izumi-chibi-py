"""The solver against the recorded answers of the Scala distage."""

import hashlib

from izumi.distage._solver.problem import is_complete
from tests.conformance.model import Model, Translation, activation_text
from tests.conformance.protocol import (
    CORPUS,
    UPSTREAM_REFUSES,
    load_corpus,
    protocol,
    upstream_module_wide_failure,
    upstream_view,
)

CASES = 56_459
IDENTICAL = 52_885
MODULE_WIDE_REFUSALS = 3_574
PARTIAL = 39_184
MODELS = 4_000
SHA256 = "182849c157e0c94f9618216bc84dee02ca5bd6081b1715c7d132f8334deae2f6"


def test_the_corpus_is_the_file_that_was_recorded() -> None:
    assert hashlib.sha256(CORPUS.read_bytes()).hexdigest() == SHA256


# Go: TestSolverMatchesUpstream.
def test_the_solver_matches_upstream_on_every_recorded_case() -> None:
    """
    A case agrees when the solver's answer, printed the way the driver prints an upstream plan,
    equals the recorded line. The one designed exception is counted apart and must be the only
    kind of difference: upstream refuses a module that has a set element or a mutator on an unset
    axis anywhere, the solver only when the key is reached.
    """
    corpus = load_corpus()
    translations: dict[str, Translation] = {}
    models: dict[str, Model] = {}
    identical = module_wide = partial = 0
    mismatches: list[str] = []
    for case in corpus.cases:
        model = case.model
        if model.id not in translations:
            translations[model.id] = model.translate()
            models[model.id] = model
        assert models[model.id] is model, f"two models are called {model.id}"
        translation = translations[model.id]
        activation = translation.activation(case.activation)
        if not is_complete(activation):
            partial += 1
        solution = translation.compiled.solve(activation)
        here = upstream_view(model, translation, solution)
        if here == case.upstream:
            identical += 1
        elif case.upstream == UPSTREAM_REFUSES and upstream_module_wide_failure(
            model, translation, activation
        ):
            module_wide += 1
        else:
            mismatches.append(
                f"model {model.id} under {{{activation_text(case.activation)}}}\n"
                f"  upstream: {case.upstream}\n  here:     {here}\n{protocol(model, [])}"
            )
    assert not mismatches, f"{len(mismatches)} mismatches with upstream:\n" + "\n".join(
        mismatches[:5]
    )
    assert (len(corpus.cases), identical, module_wide) == (CASES, IDENTICAL, MODULE_WIDE_REFUSALS)
    assert (len(corpus.models), partial) == (MODELS, PARTIAL)
