"""Tests that mutants of the solver asked for (see tools/mutate)."""

from izumi.distage._solver import NONE, Problem, Root, Status, VerifyOptions, compile


def test_a_key_that_is_provided_and_has_a_fallback_delegates() -> None:
    # nothing binds key 0; the surroundings provide it and key 1 stands in for it: the fallback
    # wins, as in the resolve of the Go solver
    key, stand_in = 0, 1
    compiled = compile(
        Problem(
            axes=(),
            keys=2,
            bindings=(),
            is_set=(False, False),
            provided=(True, True),
            fallback=(stand_in, NONE),
            roots=(Root(key, optional=False),),
        )
    )

    solution = compiled.solve(())

    assert solution.ok
    assert solution.status[key] is Status.DELEGATED
    assert solution.status[stand_in] is Status.IMPORTED
    assert solution.order == (stand_in, key)
    assert compiled.verify(VerifyOptions()).reached == (True, True)
