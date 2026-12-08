"""Verification: the tests of the Go solver, `internal/solver/verify_test.go`."""

import os
import random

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
    Verdict,
    VerifyOptions,
    compile,
)
from tests.conformance.model import Model, Translation, declare
from tests.solver.notation import definition, model, points
from tests.solver.oracle import Shape, compare, random_exclusions, random_problem

ORACLE_PROBLEMS_VARIABLE = "IZUMI_SOLVER_ORACLE_PROBLEMS"
"""The number of random problems of the oracle test; a larger run is started by setting it."""
ORACLE_PROBLEMS_DEFAULT = 20_000
ORACLE_SEED = 20261206

LARGE_VARIABLE = "IZUMI_SOLVER_LARGE"
"""Set to run the verification of 20,000 keys, which takes minutes."""

ORACLE_SHAPES = (
    # the shapes of the Go test
    Shape(max_keys=6, max_axes=3),
    Shape(sets=True, mutators=True, max_keys=6, max_axes=3),
    Shape(sets=True, mutators=True, max_keys=6, max_axes=3, exclusion=1),
    Shape(sets=True, mutators=True, max_keys=6, max_axes=3, exclusion=2),
    Shape(cycles=True, max_keys=5, max_axes=3),
    Shape(cycles=True, sets=True, mutators=True, max_keys=6, max_axes=3, exclusion=1),
    Shape(cycles=True, sets=True, mutators=True, outside=True, max_keys=7, max_axes=4, exclusion=2),
    Shape(sets=True, mutators=True, outside=True, max_keys=8, max_axes=4, exclusion=1),
    # optional dependencies, optional roots and weak elements
    Shape(optional=True, max_keys=6, max_axes=3),
    Shape(optional=True, outside=True, cycles=True, max_keys=6, max_axes=3, exclusion=1),
    Shape(sets=True, weak=True, max_keys=6, max_axes=3),
    Shape(sets=True, weak=True, max_keys=10, max_axes=2),
    Shape(sets=True, weak=True, outside=True, max_keys=8, max_axes=4),
    Shape(sets=True, weak=True, optional=True, max_keys=6, max_axes=3),
    Shape(
        sets=True,
        weak=True,
        optional=True,
        mutators=True,
        outside=True,
        max_keys=7,
        max_axes=3,
        exclusion=1,
    ),
    Shape(
        sets=True,
        weak=True,
        optional=True,
        mutators=True,
        outside=True,
        cycles=True,
        max_keys=7,
        max_axes=4,
        exclusion=2,
    ),
)


# Go: TestVerifyAgreesWithExhaustivePlanning.
def test_verification_agrees_with_planning_under_every_permitted_activation() -> None:
    """
    The gate of the verifier: on random problems its verdict is compared with planning under
    every complete permitted activation. Every finding must hold wherever its cube is permitted,
    every failing activation must be inside the cube of a finding, and the bindings ever selected
    and the keys ever reached must be the same.
    """
    problems = int(os.environ.get(ORACLE_PROBLEMS_VARIABLE, ORACLE_PROBLEMS_DEFAULT))
    rng = random.Random(ORACLE_SEED)
    failing = cycles = unused = excluding = absent = retained = dropped = weak_cycles = 0
    for at in range(problems):
        shape = ORACLE_SHAPES[at % len(ORACLE_SHAPES)]
        problem = random_problem(rng, shape)
        excluded = random_exclusions(rng, problem, shape.exclusion)
        verdict, planned = compare(f"problem {at}", compile(problem), excluded)
        failing += not verdict.ok
        cycles += any(finding.issue.kind is IssueKind.CYCLE for finding in verdict.findings)
        unused += bool(verdict.unused)
        excluding += bool(excluded)
        absent += planned.absent
        retained += planned.retained
        dropped += planned.dropped
        # without dependencies on earlier keys, a cycle goes through a weak element
        weak_cycles += planned.cycles and not shape.cycles
    # the test must keep its subject
    assert problems // 4 <= failing <= problems * 9 // 10
    assert cycles >= problems // 100
    assert unused >= problems // 20
    assert excluding >= problems // 10
    assert absent >= problems // 50
    assert retained >= problems // 50
    assert dropped >= problems // 50
    assert weak_cycles >= problems // 100


def _exclusions(
    built: Model, translation: Translation, texts: tuple[str, ...]
) -> tuple[tuple[Point, ...], ...]:
    return tuple(
        tuple(
            Point(translation.axes.index(point.axis), built.axes[point.axis].index(point.value))
            for point in points(text)
        )
        for text in texts
    )


def verify_model(built: Model, *excluded: str) -> tuple[Translation, Verdict]:
    """Verifies a model and checks the verdict against planning everywhere."""
    translation = built.translate()
    verdict, _ = compare(built.id, translation.compiled, _exclusions(built, translation, excluded))
    return translation, verdict


def unused_ids(built: Model, verdict: Verdict) -> str:
    return " ".join(sorted(built.binds[at].id for at in verdict.unused))


def _f1(*f2: tuple[str, str]) -> Model:
    """F1 is A under a1:a and B, which needs F2, under a1:b; `f2` holds the definitions of F2 as
    pairs of an id and tags."""
    return model(
        "F1",
        "",
        definition("A", "F1", "a1:a"),
        definition("B", "F1", "a1:b", "F2"),
        *(definition(id, "F2", tags) for id, tags in f2),
    )


# Transcribed by the Go port from upstream PlanVerifierTest at izumi 27fc6cf7. The last column is
# what the upstream verifier answers. Where it fails a module because a binding can never be
# selected (ShadowedActivation), every complete activation still plans: here that is the list of
# unused bindings, not a failure. Where it fails with UnsaturatedAxis, the bindings in question are
# unreachable under every activation, and are unused here. A binding that is only ever part of a
# conflict is never selected either, so it is unused as well.
UPSTREAM_VERIFIER_EXPECTATIONS: list[tuple[str, Model, bool, str, str]] = [
    ("simple axis", _f1(("C", "a2:c"), ("D", "a2:d")), True, "", "passes"),
    (
        "axis fork that mentions the only applicable axis",
        _f1(("C", "a1:b a2:c"), ("D", "a1:b a2:d")),
        True,
        "",
        "passes",
    ),
    ("only choice along the only applicable axis", _f1(("C", "a1:b")), True, "", "passes"),
    (
        "axis fork with inapplicable axes",
        _f1(("C", "a1:a a2:c"), ("D", "a1:a a2:d")),
        False,
        "C D",
        "UnsaturatedAxis",
    ),
    ("only choice along inapplicable axis", _f1(("C", "a1:a")), False, "C", "UnsaturatedAxis"),
    ("missing import only for ImplB", _f1(), False, "", "MissingImport"),
    (
        "conflicting activations",
        model(
            "F1",
            "",
            definition("1", "F1", "a1:a"),
            definition("2", "F1", "a1:b"),
            definition("3", "F1", "a2:c"),
            definition("4", "F1", "a2:d"),
        ),
        False,
        "1 2 3 4",
        "UnsolvableConflict",
    ),
    (
        "axis-less unsolvable conflicts",
        model("F1", "", definition("1", "F1", ""), definition("2", "F1", "")),
        False,
        "1 2",
        "DuplicateActivations",
    ),
    (
        "less-specific activations",
        model(
            "F1",
            "",
            definition("A", "F1", "a1:a"),
            definition("A2", "F1", "a1:a a2:c"),
            definition("B", "F1", "a1:b", "F2"),
            definition("C", "F2", "a2:c"),
            definition("D", "F2", "a2:d"),
        ),
        True,
        "",
        "passes",
    ),
    (
        "specificity activation chains",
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
        True,
        "",
        "passes",
    ),
    (
        "shadowed activations",
        model(
            "F1",
            "",
            definition("A", "F1", "a1:a"),
            definition("A2", "F1", "a1:a a2:c"),
            definition("A3", "F1", "a1:a a2:d"),
            definition("A4", "F1", "a1:b"),
        ),
        True,
        "A",
        "ShadowedActivation",
    ),
    (
        "shadowed defaults",
        model(
            "F1",
            "",
            definition("A", "F1", ""),
            definition("A2", "F1", "a1:a"),
            definition("A3", "F1", "a1:b"),
        ),
        True,
        "A",
        "ShadowedActivation",
    ),
    (
        "shadowed activations in specificity chains",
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
        True,
        "A A2",
        "ShadowedActivation, twice",
    ),
]


# Go: TestUpstreamVerifierExpectations.
@pytest.mark.parametrize(
    ("built", "ok", "unused", "upstream"),
    [
        pytest.param(built, ok, unused, upstream, id=name)
        for name, built, ok, unused, upstream in UPSTREAM_VERIFIER_EXPECTATIONS
    ],
)
def test_verification_of_the_modules_of_the_upstream_verifier_tests(
    built: Model, ok: bool, unused: str, upstream: str
) -> None:
    _, verdict = verify_model(built)
    assert verdict.ok == ok, f"upstream: {upstream}; findings {verdict.findings}"
    assert unused_ids(built, verdict) == unused, f"upstream: {upstream}"


# Go: TestDeclaredChoicesKeepADefaultAlive.
def test_declared_choices_keep_a_default_alive() -> None:
    """The choices of an axis are declared, not inferred from the tags. An untagged default beside
    a binding for repo:prod is selected under every other choice of repo, if there is one."""
    built = model("T", "", definition("I0", "T", ""), definition("I1", "T", "repo:prod"))
    _, verdict = verify_model(built)
    # with prod as the only choice the default is never selected
    assert verdict.ok
    assert unused_ids(built, verdict) == "I0"

    declare(built, "repo", "dummy")
    _, verdict = verify_model(built)
    assert verdict.ok
    assert unused_ids(built, verdict) == ""

    # with dummy excluded the default is unused again; with prod excluded the binding for prod
    # could not apply anyway, which is not worth a report
    _, verdict = verify_model(built, "repo:dummy")
    assert unused_ids(built, verdict) == "I0"
    _, verdict = verify_model(built, "repo:prod")
    assert verdict.ok
    assert unused_ids(built, verdict) == ""


# Go: TestDeclaredChoicesKeepADefaultAlive, the last case.
def test_a_binding_of_a_key_that_the_roots_never_reach_is_not_unused() -> None:
    far = model(
        "T",
        "",
        definition("t", "T", ""),
        definition("u", "U", ""),
        definition("w", "W", "repo:prod", "U"),
    )
    _, verdict = verify_model(far)
    assert verdict.ok
    assert unused_ids(far, verdict) == ""


# Go: TestHolesAcrossTwoAxesAreFound.
def test_a_product_of_two_axes_that_is_not_covered_is_found() -> None:
    """The holes of the upstream verifier: each axis taken alone is covered, their product is
    not."""
    built = model(
        "K", "", definition("b10", "K", "x0:v1 x1:v0"), definition("b11", "K", "x0:v0 x1:v1")
    )
    _, verdict = verify_model(built)
    # one issue, found in both uncovered corners
    assert [(finding.issue.kind, finding.regions) for finding in verdict.findings] == [
        (IssueKind.MISSING, 2)
    ]
    # the counterexample is one of the two uncovered corners
    example = verdict.findings[0].example
    assert example[0] == example[1]


# Go: TestJointlyExcludedRegion.
def test_a_region_that_only_several_exclusions_forbid_together_is_not_examined() -> None:
    """The same part of the graph is reached again where it is permitted, and fails there. Random
    problems rarely have this shape."""
    built = model(
        "R",
        "",
        definition("r0", "R", "s:v0", "K"),
        definition("r1", "R", "s:v1", "K"),
        definition("k1", "K", "q:v1"),  # nothing for q:v0
        definition("y", "Y", "q:v0"),
        definition("z0", "Z", "p:v0"),
        definition("z1", "Z", "p:v1"),
    )
    _, verdict = verify_model(built, "p:v0 s:v0 q:v0", "p:v1 s:v0 q:v0")
    # the failure under s:v1 q:v0
    assert [finding.issue.kind for finding in verdict.findings] == [IssueKind.MISSING]
    # with the other half forbidden as well, nothing fails
    _, verdict = verify_model(built, "p:v0 s:v0 q:v0", "p:v1 s:v0 q:v0", "s:v1 q:v0")
    assert verdict.ok, verdict.findings


# Go: TestCyclesMustBeRealisable.
def test_a_cycle_is_a_failure_only_if_some_activation_selects_all_its_edges() -> None:
    # x depends on y under prod only, y depends on x always: a cycle under prod
    real = model(
        "Y",
        "",
        definition("xp", "X", "repo:prod", "Y"),
        definition("xd", "X", "repo:dummy"),
        definition("y", "Y", "", "X"),
    )
    _, verdict = verify_model(real)
    assert [(f.issue.kind, len(f.issue.cycle)) for f in verdict.findings] == [(IssueKind.CYCLE, 2)]
    prod = real.axes["repo"].index("prod")
    assert verdict.findings[0].cube[0] == prod
    assert verdict.findings[0].example[0] == prod
    _, verdict = verify_model(real, "repo:prod")
    assert verdict.ok, verdict.findings

    # x depends on y under prod, y on x under dummy: no activation has both edges
    never = model(
        "X",
        "",
        definition("xp", "X", "repo:prod", "Y"),
        definition("xd", "X", "repo:dummy"),
        definition("yd", "Y", "repo:dummy", "X"),
        definition("yp", "Y", "repo:prod"),
    )
    _, verdict = verify_model(never)
    assert verdict.ok, verdict.findings


# Go: TestCyclesMustBeRealisable, the key that depends on itself.
def test_verification_finds_a_key_that_depends_on_itself() -> None:
    _, verdict = verify_model(model("S", "", definition("s", "S", "", "S")))
    assert [finding.issue.cycle for finding in verdict.findings] == [(0,)]


# Go: TestCyclesMustBeRealisable, the last case.
def test_one_cycle_met_from_different_sides_is_one_finding() -> None:
    """Under r:a the search goes K, Y, X and closes the cycle of X and Y at Y; under r:b it goes
    K, X, Y and closes it at X."""
    sides = model(
        "K",
        "",
        definition("ka", "K", "r:a", "Y"),
        definition("kb", "K", "r:b", "X"),
        definition("x", "X", "", "Y"),
        definition("y", "Y", "", "X", "K"),
    )
    _, verdict = verify_model(sides)
    # keys by first mention: K=0, Y=1, X=2; the cycles are {K,Y}, {K,X,Y} and {Y,X}
    assert sorted(finding.issue.cycle for finding in verdict.findings) == [
        (0, 1),
        (0, 2, 1),
        (1, 2),
    ]


def _two_choices() -> Translation:
    return model("K", "", definition("a", "K", "x:v0"), definition("b", "K", "x:v1")).translate()


# Go: TestVerifyOptions.
@pytest.mark.parametrize(
    ("options", "complaint"),
    [
        pytest.param(VerifyOptions(excluded=((),)), "is empty", id="empty exclusion"),
        pytest.param(
            VerifyOptions(excluded=((Point(0, 7),),)), "invalid point", id="invalid point"
        ),
        pytest.param(
            VerifyOptions(excluded=((Point(0, 0), Point(0, 1)),)),
            "two points on axis",
            id="two points on one axis",
        ),
        pytest.param(VerifyOptions(budget=-1), "the budget is negative", id="negative budget"),
    ],
)
def test_verify_rejects_invalid_options(options: VerifyOptions, complaint: str) -> None:
    with pytest.raises(ValueError, match=complaint):
        _two_choices().compiled.verify(options)


# Go: TestVerifyOptions.
def test_a_budget_that_does_not_suffice_gives_an_incomplete_verdict_which_is_not_a_success() -> (
    None
):
    compiled = _two_choices().compiled
    verdict = compiled.verify(VerifyOptions(budget=1))
    assert verdict.incomplete
    assert not verdict.ok
    assert verdict.examined == 1
    assert verdict.unused == ()

    verdict = compiled.verify(VerifyOptions(budget=3))  # three pairs suffice
    assert not verdict.incomplete
    assert verdict.ok
    assert verdict.examined == 3


def test_a_budget_of_zero_examines_nothing_and_gives_an_incomplete_verdict() -> None:
    """Zero is not a default, as it is in Go."""
    verdict = _two_choices().compiled.verify(VerifyOptions(budget=0))
    assert verdict.incomplete
    assert not verdict.ok
    assert verdict.examined == 0
    assert verdict.findings == ()
    assert verdict.reached == (False,)


# Go: TestVerifyOptions.
def test_the_same_problem_gives_the_same_verdict() -> None:
    compiled = _two_choices().compiled
    assert compiled.verify(VerifyOptions()) == compiled.verify(VerifyOptions())


# ---- size ----


def layered(rng: random.Random, keys: int, axes: int, choices: int) -> Problem:
    """Builds a problem in which every key has a binding under every activation, so that nothing
    lets verification stop early. Three keys in ten fork on one axis."""
    bindings: list[Binding] = []

    def deps(key: int) -> tuple[Dep, ...]:
        if key + 1 == keys:
            return ()
        reach = min(keys - key - 1, 40)
        return tuple(Dep(key + 1 + rng.randrange(reach), optional=False) for _ in range(2))

    for key in range(keys):
        if rng.random() < 0.3:
            axis = rng.randrange(axes)
            for choice in range(choices):
                bindings.append(Binding(key, Kind.DEFINE, (Point(axis, choice),), deps(key), NONE))
        else:
            bindings.append(Binding(key, Kind.DEFINE, (), deps(key), NONE))
    return Problem(
        axes=(choices,) * axes,
        keys=keys,
        bindings=tuple(bindings),
        is_set=(False,) * keys,
        provided=(False,) * keys,
        fallback=(NONE,) * keys,
        roots=(Root(0, optional=False),),
    )


# Go: TestVerifyScale. The problems are not Go's, which come from Go's generator of random
# numbers, so the numbers of pairs are not Go's either. Go's limits of time are left out.
@pytest.mark.parametrize(
    ("keys", "axes", "choices", "pairs"),
    [
        pytest.param(2000, 8, 3, 36605, id="6,561 activations"),
        pytest.param(5000, 16, 2, 63969, id="65,536 activations"),
        pytest.param(
            20000,
            20,
            3,
            3130426,
            id="3.5e9 activations",
            marks=pytest.mark.skipif(
                LARGE_VARIABLE not in os.environ, reason=f"set {LARGE_VARIABLE}"
            ),
        ),
    ],
)
def test_verification_of_spaces_too_large_to_enumerate(
    keys: int, axes: int, choices: int, pairs: int
) -> None:
    """The number of pairs examined is fixed by the seed; it grows if partial activations that a
    more general one covers are no longer dropped."""
    compiled = compile(layered(random.Random(1), keys, axes, choices))
    verdict = compiled.verify(VerifyOptions())
    assert verdict.ok, verdict.findings
    assert verdict.examined == pairs


# Go: FuzzVerify, on its seed corpus.
@pytest.mark.parametrize("seed", range(16))
def test_verification_agrees_with_planning_on_the_shapes_of_the_fuzz_seeds(seed: int) -> None:
    bits = seed * 37
    shape = Shape(
        cycles=bits & 1 != 0,
        sets=bits & 2 != 0,
        mutators=bits & 4 != 0,
        outside=bits & 8 != 0,
        max_keys=3 + (bits >> 4 & 7),
        max_axes=1 + (bits >> 7 & 3),
        exclusion=(bits >> 9) % 3,
    )
    rng = random.Random(seed)
    for _ in range(50):
        problem = random_problem(rng, shape)
        excluded = random_exclusions(rng, problem, shape.exclusion)
        compare(f"seed {seed}, shape {shape}", compile(problem), excluded)
