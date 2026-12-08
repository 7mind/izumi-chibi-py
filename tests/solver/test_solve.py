"""Planning under one activation: the tests of the Go solver, `internal/solver/solve_test.go`."""

import dataclasses
import random
from typing import cast

import pytest

from izumi.distage._solver import (
    NONE,
    Binding,
    Dep,
    IssueKind,
    Kind,
    Point,
    Problem,
    Root,
    Status,
    compile,
)
from tests.conformance.model import GenOptions, Model, activation_text, declare, generate
from tests.conformance.protocol import protocol, upstream_module_wide_failure
from tests.solver.notation import definition, element, model, mutator, plan, render

FORK_2 = (definition("C", "F2", "a2:c"), definition("D", "F2", "a2:d"))

# Expectations transcribed by the Go port from upstream tests at izumi 27fc6cf7:
# distage-core/src/test/scala/izumi/distage/injector/AxisTest.scala and the injector assertions
# inside PlanVerifierTest.scala. A key that upstream leaves as an import shows as "import:key".
UPSTREAM_INJECTOR_EXPECTATIONS: list[tuple[str, Model, list[tuple[str, str]]]] = [
    (
        "AxisTest: choose between dependency implementations",
        model("T", "", definition("I0", "T", "repo:dummy"), definition("I1", "T", "repo:prod")),
        [("repo:prod", "T=I1"), ("repo:dummy", "T=I0")],
    ),
    (
        "AxisTest: remove the sole existing implementation if the opposite axis is the current choice",
        model("T", "", definition("I0", "T", "repo:dummy")),
        [("repo:prod", "import:T")],
    ),
    (
        "AxisTest: an implementation with no axis and one with the current/opposite/unset choice",
        model("T", "", definition("I0", "T", ""), definition("I1", "T", "repo:prod")),
        [("repo:prod", "T=I1"), ("repo:dummy", "T=I0"), ("", "FAIL"), ("mode:prod", "FAIL")],
    ),
    (
        "AxisTest: an implementation with no axis and one with more choices than the current choice",
        model("T", "", definition("I0", "T", ""), definition("I1", "T", "repo:prod mode:prod")),
        [("mode:prod", "FAIL")],
    ),
    (
        "AxisTest: a sole existing implementation with an axis is selected unless contradicted",
        model("T", "", definition("I1", "T", "repo:prod mode:prod")),
        [("repo:prod", "T=I1"), ("mode:prod", "T=I1"), ("", "T=I1")],
    ),
    (
        "AxisTest #1221: choose set elements with expected axis tag",
        model(
            "S",
            "S",
            element("e1", "S", "repo:prod"),
            element("e2", "S", "repo:dummy"),
            element("e5", "S", ""),
        ),
        [("repo:dummy", "S=[e2+e5]")],
    ),
    (
        "AxisTest #1221: throw on elements with at least one undefined axis",
        model("S", "S", element("e1", "S", "repo:prod"), element("e5", "S", "")),
        [("", "FAIL")],
    ),
    (
        "AxisTest #1221: throw on elements with an undefined axis (several elements)",
        model(
            "S",
            "S",
            element("e1", "S", "repo:prod"),
            element("e2", "S", "repo:dummy"),
            element("e3", "S", "repo:dummy mode:test"),
            element("e5", "S", ""),
        ),
        [("", "FAIL")],
    ),
    (
        "AxisTest: exclude set elements with unselected unsaturated axis",
        model("S", "S", element("e1", "S", "repo:prod")),
        [("repo:dummy", "S=[]"), ("repo:prod", "S=[e1]")],
    ),
    (
        "AxisTest: choose according to specificity rules, defaults module",
        model("C", "", definition("Green", "C", ""), definition("RED", "C", "style:allcaps")),
        [("style:allcaps", "C=RED"), ("style:normal", "C=Green"), ("", "FAIL")],
    ),
    (
        "AxisTest: choose according to specificity rules, specificity module",
        model(
            "C",
            "",
            definition("Blue", "C", "mode:test"),
            definition("Green", "C", "mode:prod"),
            definition("RED", "C", "mode:prod style:allcaps"),
        ),
        [
            ("mode:prod style:allcaps", "C=RED"),
            ("mode:test style:allcaps", "C=Blue"),
            ("mode:prod style:normal", "C=Green"),
            ("mode:test", "C=Blue"),
            ("style:normal", "FAIL"),
        ],
    ),
    (
        "PlanVerifierTest: Verifier flags conflicting activations",
        model(
            "F1",
            "",
            definition("1", "F1", "a1:a"),
            definition("2", "F1", "a1:b"),
            definition("3", "F1", "a2:c"),
            definition("4", "F1", "a2:d"),
        ),
        [("a1:b a2:d", "FAIL"), ("a1:b", "FAIL")],
    ),
    (
        "PlanVerifierTest: Verifier flags conflicting activations in dependency",
        model(
            "F1",
            "",
            definition("B", "F1", "a1:a", "F2"),
            definition("B2", "F1", "a1:b", "F2"),
            definition("C", "F2", "a1:a"),
            definition("D", "F2", "a1:b"),
            definition("C2", "F2", "a2:c"),
            definition("D2", "F2", "a2:d"),
        ),
        [("a1:b a2:d", "FAIL")],
    ),
    (
        "PlanVerifierTest: Verifier flags conflicting activations with partially shared axis",
        model(
            "F1",
            "",
            definition("1", "F1", "a1:a a3:e"),
            definition("2", "F1", "a1:b a3:f"),
            definition("3", "F1", "a1:a a2:c"),
            definition("4", "F1", "a1:b a2:d"),
        ),
        [("a1:b a2:d", "FAIL"), ("a1:b", "FAIL")],
    ),
    (
        "PlanVerifierTest: Verifier flags shadowed activations",
        model(
            "F1",
            "",
            definition("A", "F1", "a1:a"),
            definition("A2", "F1", "a1:a a2:c"),
            definition("A3", "F1", "a1:a a2:d"),
            definition("A4", "F1", "a1:b"),
        ),
        [("a1:a a2:c", "F1=A2"), ("a1:a", "FAIL")],
    ),
    (
        "PlanVerifierTest: Verifier flags shadowed defaults",
        model(
            "F1",
            "",
            definition("A", "F1", ""),
            definition("A2", "F1", "a1:a"),
            definition("A3", "F1", "a1:b"),
        ),
        [("a1:b", "F1=A3"), ("", "FAIL")],
    ),
    (
        "PlanVerifierTest: Verifier handles less-specific activations",
        model(
            "F1",
            "",
            definition("A", "F1", "a1:a"),
            definition("A2", "F1", "a1:a a2:c"),
            definition("B", "F1", "a1:b", "F2"),
            *FORK_2,
        ),
        [
            ("a1:a", "FAIL"),
            ("a1:a a2:d", "F1=A"),
            ("a1:a a2:c", "F1=A2"),
            ("a1:b", "FAIL"),
            ("a1:b a2:c", "F1=B F2=C"),
            ("a1:b a2:d", "F1=B F2=D"),
        ],
    ),
    (
        "PlanVerifierTest: Verifier flags shadowed activations in specificity activation chains",
        model(
            "F1",
            "",
            definition("A", "F1", "a1:a"),
            definition("A5", "F1", "a1:a a2:d"),
            definition("A2", "F1", "a1:a a2:c"),
            definition("A3", "F1", "a1:a a2:c a3:e"),
            definition("A4", "F1", "a1:a a2:c a3:f"),
            definition("A6", "F1", "a1:b"),
        ),
        [
            ("a1:a", "FAIL"),
            ("a1:a a2:d", "F1=A5"),
            ("a1:a a2:d a3:f", "F1=A5"),
            ("a1:a a2:c", "FAIL"),
            ("a1:a a2:c a3:e", "F1=A3"),
            ("a1:a a2:c a3:f", "F1=A4"),
            ("a1:b", "F1=A6"),
            ("a1:b a2:d", "F1=A6"),
            ("a1:b a2:c", "F1=A6"),
            ("a1:b a2:c a3:e", "F1=A6"),
        ],
    ),
    (
        "PlanVerifierTest: Verifier handles specificity activation chains",
        model(
            "F1",
            "",
            definition("A2", "F1", "a1:a"),
            definition("A5", "F1", "a1:a a2:d"),
            definition("A4", "F1", "a1:a a2:c a3:f"),
            definition("B", "F1", "a1:b a2:c", "F2"),
            definition("A6", "F1", "a1:b a2:d"),
            definition("CE", "F2", "a2:c a3:e"),
            definition("C", "F2", "a2:c"),
        ),
        [
            ("a1:a", "FAIL"),
            ("a1:a a2:d", "F1=A5"),
            ("a1:a a2:d a3:f", "F1=A5"),
            ("a1:a a2:c", "FAIL"),
            ("a1:a a2:c a3:e", "F1=A2"),
            ("a1:a a2:c a3:f", "F1=A4"),
            ("a1:b", "FAIL"),
            ("a1:b a2:d", "F1=A6"),
            ("a1:b a2:c", "FAIL"),
            ("a1:b a2:c a3:e", "F1=B F2=CE"),
            ("a1:b a2:c a3:f", "F1=B F2=C"),
            ("a1:b a2:d a3:e", "F1=A6"),
            ("a1:b a2:d a3:f", "F1=A6"),
        ],
    ),
]


# Go: TestUpstreamInjectorExpectations.
@pytest.mark.parametrize(
    ("built", "cases"),
    [pytest.param(built, cases, id=name) for name, built, cases in UPSTREAM_INJECTOR_EXPECTATIONS],
)
def test_planning_gives_what_the_upstream_injector_tests_expect(
    built: Model, cases: list[tuple[str, str]]
) -> None:
    for activation, expected in cases:
        translation, solution = plan(built, activation)
        got = render(built, translation, solution)
        assert got == expected, f"under {{{activation}}}: issues {solution.issues}"


# Go: TestMutators.
def test_mutators_are_applied_in_declaration_order_dropped_when_contradicted_and_fail_unset() -> (
    None
):
    built = model(
        "X",
        "",
        definition("x", "X", ""),
        mutator("m1", "X", ""),
        mutator("m2", "X", "repo:prod", "Y"),
        mutator("m3", "X", ""),
        definition("y", "Y", ""),
    )
    declare(built, "repo", "dummy")

    translation, solution = plan(built, "repo:prod")
    x, y = translation.key_index["X"], translation.key_index["Y"]
    assert solution.ok
    assert solution.mutators[x] == (1, 2, 3)
    assert solution.status[y] is Status.BOUND  # the dependencies of a mutator are reached

    _, solution = plan(built, "repo:dummy")
    assert solution.ok
    assert solution.mutators[x] == (1, 3)
    assert solution.status[y] is Status.UNREACHED

    _, solution = plan(built, "")
    assert [(issue.kind, issue.axis) for issue in solution.issues] == [
        (IssueKind.UNDETERMINED_MUTATOR, 0)
    ]


# Go: TestMutators, the last case.
def test_a_mutator_whose_key_has_no_definition_is_an_issue() -> None:
    built = model("X", "", definition("x", "X", "repo:prod"), mutator("m1", "X", ""))
    declare(built, "repo", "dummy")
    _, solution = plan(built, "repo:dummy")
    assert [issue.kind for issue in solution.issues] == [IssueKind.MUTATOR_WITHOUT_DEFINITION]


# Go: TestUnreachedBindingsAreNotExamined.
def test_bindings_of_unreached_keys_are_not_examined() -> None:
    """A set element or a mutator on an unset axis fails only when its key is reached. Upstream
    refuses such a module wherever the binding is."""
    built = model(
        "R",
        "S",
        definition("r", "R", ""),
        element("e", "S", "repo:prod"),
        definition("u", "U", ""),
        mutator("mu", "U", "repo:prod"),
        definition("c1", "C", ""),  # an outright conflict, unreached as well
        definition("c2", "C", ""),
    )
    translation, solution = plan(built, "")
    assert solution.ok, solution.issues
    # the model is one that upstream refuses
    assert upstream_module_wide_failure(built, translation, translation.activation({}))


def _a_needs_b_and_c(
    provided: tuple[int, ...] = (), fallback: tuple[tuple[int, int], ...] = ()
) -> Problem:
    """A (0) depends on B (1) and C (2), which nothing binds; key 3 stands for B in an enclosing
    scope."""
    stand_ins = dict(fallback)
    return Problem(
        axes=(),
        keys=4,
        bindings=(Binding(0, Kind.DEFINE, (), (Dep(1, False), Dep(2, False)), NONE),),
        is_set=(False,) * 4,
        provided=tuple(key in provided for key in range(4)),
        fallback=tuple(stand_ins.get(key, NONE) for key in range(4)),
        roots=(Root(0, False),),
    )


# Go: TestProvidedFallbackAndMissing.
def test_a_missing_key_is_recorded_with_its_path_and_the_others_are_still_resolved() -> None:
    a, b, c = 0, 1, 2
    solution = compile(_a_needs_b_and_c()).solve(())
    assert [(issue.kind, issue.key) for issue in solution.issues] == [
        (IssueKind.MISSING, b),
        (IssueKind.MISSING, c),
    ]
    assert solution.status[a] is Status.BOUND
    assert solution.status[b] is Status.FAILED
    assert solution.path(c) == (a, c)


# Go: TestProvidedFallbackAndMissing.
def test_a_provided_key_is_imported_and_ordered_before_what_needs_it() -> None:
    a, b, c = 0, 1, 2
    solution = compile(_a_needs_b_and_c(provided=(b, c))).solve(())
    assert solution.ok
    assert solution.status[b] is Status.IMPORTED
    assert solution.order == (b, c, a)


# Go: TestProvidedFallbackAndMissing.
def test_a_key_without_a_binding_delegates_to_its_fallback() -> None:
    b, c, outer = 1, 2, 3
    # B falls back to the outer key, which is provided there; C stays unbound
    solution = compile(_a_needs_b_and_c(provided=(outer,), fallback=((b, outer),))).solve(())
    assert [issue.key for issue in solution.issues] == [c]
    assert solution.status[b] is Status.DELEGATED
    assert solution.status[outer] is Status.IMPORTED


# Go: TestProvidedFallbackAndMissing.
def test_a_fallback_is_used_only_when_nothing_binds_the_key() -> None:
    b, c = 1, 2
    base = _a_needs_b_and_c(fallback=((b, c),))
    bound = dataclasses.replace(
        base, bindings=(*base.bindings, Binding(b, Kind.DEFINE, (), (), NONE))
    )
    assert compile(bound).solve(()).status[b] is Status.BOUND


# Go: TestCycle.
def test_a_cycle_among_the_selected_bindings_is_an_issue_that_lists_its_keys() -> None:
    built = model(
        "A",
        "",
        definition("a", "A", "", "B"),
        definition("b", "B", "", "C"),
        definition("c1", "C", "x:1", "A"),
        definition("c2", "C", "x:2"),
    )
    translation, solution = plan(built, "x:1")
    keys = translation.key_index
    assert [(issue.kind, issue.cycle) for issue in solution.issues] == [
        (IssueKind.CYCLE, (keys["A"], keys["B"], keys["C"]))
    ]
    # the cycle exists only under x:1
    _, solution = plan(built, "x:2")
    assert solution.ok, solution.issues


# Go: TestCycle, the last case.
def test_a_key_that_depends_on_itself_is_a_cycle() -> None:
    _, solution = plan(model("A", "", definition("a", "A", "", "A")), "")
    assert [issue.kind for issue in solution.issues] == [IssueKind.CYCLE]


# Go: TestUndeterminedSelectionIsReported.
def test_a_definition_selected_while_undetermined_is_reported() -> None:
    built = model("T", "", definition("only", "T", "repo:prod"))
    _, solution = plan(built, "")
    assert solution.ok
    assert solution.undetermined == (0,)
    _, solution = plan(built, "repo:prod")
    assert solution.undetermined == ()


def _base() -> Problem:
    return Problem(
        axes=(2,),
        keys=2,
        bindings=(),
        is_set=(False, True),
        provided=(False, False),
        fallback=(NONE, NONE),
        roots=(),
    )


def _with_binding(
    key: int,
    kind: Kind = Kind.DEFINE,
    tags: tuple[Point, ...] = (),
    deps: tuple[Dep, ...] = (),
    target: int = NONE,
) -> Problem:
    return dataclasses.replace(_base(), bindings=(Binding(key, kind, tags, deps, target),))


# Go: TestCompileRejectsMalformedProblems. Go's "unknown kind of binding" cannot be written here.
@pytest.mark.parametrize(
    ("malformed", "complaint"),
    [
        pytest.param(dataclasses.replace(_base(), is_set=(False,)), "per-key", id="per-key length"),
        pytest.param(dataclasses.replace(_base(), keys=-1), "negative", id="negative key count"),
        pytest.param(
            dataclasses.replace(_base(), axes=(0,)), "no choices", id="axis without choices"
        ),
        pytest.param(_with_binding(5), "invalid key", id="binding key"),
        pytest.param(_with_binding(0, tags=(Point(3, 0),)), "invalid tag", id="tag axis"),
        pytest.param(_with_binding(0, tags=(Point(0, 2),)), "invalid tag", id="tag choice"),
        pytest.param(
            _with_binding(0, tags=(Point(0, 0), Point(0, 1))), "two tags", id="two tags on one axis"
        ),
        pytest.param(_with_binding(0, deps=(Dep(9, False),)), "invalid key 9", id="dependency"),
        pytest.param(_with_binding(1), "defines the set", id="definition of a set"),
        pytest.param(_with_binding(1, Kind.MUTATE), "mutates the set", id="mutator of a set"),
        pytest.param(_with_binding(0, Kind.ELEMENT), "not a set", id="element of a non-set"),
        pytest.param(dataclasses.replace(_base(), roots=(Root(2, False),)), "not a key", id="root"),
        pytest.param(
            dataclasses.replace(_base(), fallback=(0, NONE)), "fallback", id="fallback to itself"
        ),
        pytest.param(
            dataclasses.replace(_base(), fallback=(7, NONE)), "fallback", id="fallback out of range"
        ),
        # the extensions
        pytest.param(
            _with_binding(0, Kind.WEAK_ELEMENT, target=1),
            "not a set",
            id="weak element of a non-set",
        ),
        pytest.param(
            _with_binding(1, Kind.WEAK_ELEMENT),
            "invalid target",
            id="weak element without a target",
        ),
        pytest.param(
            _with_binding(1, Kind.WEAK_ELEMENT, target=2), "invalid target", id="weak target"
        ),
        pytest.param(
            _with_binding(1, Kind.WEAK_ELEMENT, deps=(Dep(0, False),), target=0),
            "has dependencies",
            id="weak element with dependencies",
        ),
        pytest.param(_with_binding(0, target=1), "not a weak element", id="target of a definition"),
        pytest.param(
            _with_binding(1, Kind.ELEMENT, target=0),
            "not a weak element",
            id="target of an element",
        ),
    ],
)
def test_compile_rejects_a_malformed_problem(malformed: Problem, complaint: str) -> None:
    compile(_base())  # the base problem is valid
    with pytest.raises(ValueError, match=complaint):
        compile(malformed)


def test_compile_fails_on_a_binding_whose_kind_is_none_of_the_kinds() -> None:
    forged = dataclasses.replace(_base(), bindings=(Binding(0, cast(Kind, 99), (), (), NONE),))
    with pytest.raises(AssertionError):
        compile(forged)


def test_compile_names_every_defect_at_once() -> None:
    malformed = dataclasses.replace(
        _with_binding(1, tags=(Point(0, 5),)), axes=(2, 0), roots=(Root(9, False),)
    )
    with pytest.raises(ValueError) as raised:
        compile(malformed)
    assert str(raised.value).splitlines() == [
        "axis 1 has no choices",
        "root 9 is not a key",
        "binding 0 has an invalid tag 0:5",
        "binding 0 defines the set key 1",
    ]


# Go: TestCompileRejectsMalformedProblems, the activations.
@pytest.mark.parametrize(
    "activation",
    [
        pytest.param((), id="too short"),
        pytest.param((2,), id="choice out of range"),
        pytest.param((-2,), id="negative"),
    ],
)
def test_solve_rejects_an_activation_that_does_not_fit(activation: tuple[int, ...]) -> None:
    with pytest.raises(ValueError):
        compile(_base()).solve(activation)


# Go: TestOrderIsTopologicalAndDeterministic.
def test_order_lists_every_key_after_its_dependencies_and_solving_twice_gives_the_same() -> None:
    rng = random.Random(1)
    for at in range(3000):
        built = generate(
            rng, f"m{at}", GenOptions(sets=True, mutators=True, max_keys=10, max_axes=4)
        )
        translation = built.translate()
        bindings = translation.problem.bindings
        for named in built.activations(partial=False):
            activation = translation.activation(named)
            solution = translation.compiled.solve(activation)
            assert solution == translation.compiled.solve(activation), (
                f"model {at}: two runs differ"
            )
            if not solution.ok:
                continue
            position = {key: place for place, key in enumerate(solution.order)}
            for key in solution.order:
                selected = [*solution.mutators[key], *solution.members[key]]
                if solution.definition[key] != NONE:
                    selected.append(solution.definition[key])
                for binding in selected:
                    for dep in bindings[binding].deps:
                        assert position.get(dep.key, len(position)) < position[key], (
                            f"model {at} under {{{activation_text(named)}}}: "
                            f"{translation.keys[key]} is ordered before its dependency "
                            f"{translation.keys[dep.key]}\n{protocol(built, [])}"
                        )


# Go: TestCompletionsPreserveASuccessfulPlan. The extended form is in test_extensions.py.
def test_completing_an_activation_preserves_a_successful_plan() -> None:
    """
    A plan that succeeds under a partial activation survives every completion of it: no key gets
    another binding and nothing new is reached. The only possible change is that a definition
    which was the sole candidate while one of its axes was unset disappears.
    """
    rng = random.Random(99)
    checked = identical = shrunk = 0
    for at in range(4000):
        built = generate(
            rng, f"m{at}", GenOptions(sets=True, mutators=True, max_keys=6, max_axes=3)
        )
        translation = built.translate()
        compiled = translation.compiled
        complete = built.activations(partial=False)
        for partial in built.activations(partial=True):
            if len(partial) == len(built.axes):
                continue
            base = compiled.solve(translation.activation(partial))
            if not base.ok:
                continue
            for completion in complete:
                if any(completion[axis] != value for axis, value in partial.items()):
                    continue
                checked += 1
                got = compiled.solve(translation.activation(completion))
                what = (
                    f"model {at}, the plan under {{{activation_text(partial)}}} against the one "
                    f"under {{{activation_text(completion)}}}\n{protocol(built, [])}"
                )
                for issue in got.issues:
                    # the only admissible change: a key lost its sole, undetermined definition
                    assert issue.kind is IssueKind.MISSING, what
                    assert base.definition[issue.key] in base.undetermined, what
                for key, status in enumerate(got.status):
                    if status is Status.BOUND:
                        assert base.status[key] is Status.BOUND, what
                        assert got.definition[key] == base.definition[key], what
                        assert got.mutators[key] == base.mutators[key], what
                        assert got.members[key] == base.members[key], what
                if got.ok:
                    identical += 1
                else:
                    shrunk += 1
    # the test must keep its subject
    assert checked >= 5000
    assert shrunk > 0
    assert identical > 0
