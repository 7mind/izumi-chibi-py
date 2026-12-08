"""The recorded answers of the Scala distage, replayed through the public API."""

from izumi.distage import Injector, PlannerInput, PlanningError
from tests.conformance.model import Translation, activation_text
from tests.conformance.protocol import (
    UPSTREAM_REFUSES,
    load_corpus,
    protocol,
    upstream_module_wide_failure,
)
from tests.conformance.protocol import upstream_view as solver_view
from tests.planner.support import BuiltModel, Calls, Everything, build_model, upstream_view

CASES = 56_459
IDENTICAL = 52_885
MODULE_WIDE_REFUSALS = 3_574


# Go: TestCorpusThroughThePublicAPI.
def test_the_planner_matches_upstream_on_every_recorded_case() -> None:
    """
    Every model of the corpus is built as a module with the DSL and planned under every recorded
    activation. A key that nothing binds is an import upstream; here that needs an injector whose
    parent has every key.

    Every case must give what the solver gives on the model directly, which the replay test of
    the solver compares with upstream: equal, or different only by upstream's module-wide check of
    set elements and modifications. No provider may run.
    """
    corpus = load_corpus()
    calls = Calls()
    injector = Injector(Everything())
    built: dict[str, BuiltModel] = {}
    translations: dict[str, Translation] = {}
    identical = module_wide = 0
    for case in corpus.cases:
        model = case.model
        if model.id not in built:
            built[model.id] = build_model(model, calls)
            translations[model.id] = model.translate()
        module = built[model.id]
        where = f"model {model.id} under {{{activation_text(case.activation)}}}"
        try:
            plan = injector.plan(
                PlannerInput(
                    [module.module], module.roots(model), module.activation(case.activation)
                )
            )
        except PlanningError:
            here = UPSTREAM_REFUSES
        else:
            here = upstream_view(module, plan)

        translation = translations[model.id]
        activation = translation.activation(case.activation)
        solved = solver_view(model, translation, translation.compiled.solve(activation))
        assert here == solved, (
            f"{where}: the planner and the solver disagree\n"
            f"  planner: {here}\n  solver:  {solved}\n{protocol(model, [])}"
        )
        if here == case.upstream:
            identical += 1
        elif case.upstream == UPSTREAM_REFUSES and upstream_module_wide_failure(
            model, translation, activation
        ):
            module_wide += 1
        else:
            raise AssertionError(
                f"{where}\n  upstream: {case.upstream}\n  here:     {here}\n{protocol(model, [])}"
            )
    assert (len(corpus.cases), identical, module_wide) == (CASES, IDENTICAL, MODULE_WIDE_REFUSALS)
    assert len(corpus.cases) - identical - module_wide == 0
    assert calls.count == 0, f"planning ran providers {calls.count} times"
