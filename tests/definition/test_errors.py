"""The errors of the package: their hierarchy and their texts."""

import dataclasses
import pickle

import pytest

import izumi.distage
from izumi.distage import (
    Activation,
    ActivationError,
    Binding,
    BindingKind,
    DefinitionError,
    DIKey,
    DistageError,
    FactoryArgumentError,
    Functoid,
    Issue,
    IssueKind,
    Lifecycle,
    LocatorClosedError,
    MissingInstanceError,
    Origin,
    PlanningError,
    ProvisioningError,
    ReleaseError,
    StandardAxis,
    SubcontextError,
    VerificationError,
    errors,
)
from izumi.distage.bindings import FunctoidImpl, Implementation, ResourceImpl, ValueImpl
from izumi.distage.keys import key_of
from izumi.distage.verify import Failure, Report
from tests.definition.support import untyped

Repo = StandardAxis.Repo

A, B, C = key_of(int, "a"), key_of(int, "b"), key_of(int, "c")


def make(name: str, line: int, implementation: Implementation | None = None) -> Binding:
    return Binding(
        key_of(int, name),
        BindingKind.MAKE,
        frozenset(),
        ValueImpl(1) if implementation is None else implementation,
        Origin("/src/app/definitions.py", line),
        (),
    )


def issue(
    kind: IssueKind,
    *,
    path: tuple[DIKey[object], ...] = (),
    bindings: tuple[Binding, ...] = (),
    axis: object = None,
    cycle: tuple[DIKey[object], ...] = (),
) -> Issue:
    return Issue(kind, C, path, bindings, untyped(axis), cycle)


# ---- the hierarchy ----


def test_every_error_is_a_distage_error() -> None:
    for error in (
        DefinitionError,
        ActivationError,
        PlanningError,
        ProvisioningError,
        ReleaseError,
        MissingInstanceError,
        LocatorClosedError,
        FactoryArgumentError,
        SubcontextError,
        VerificationError,
    ):
        assert issubclass(error, DistageError), error
    assert issubclass(DistageError, Exception)


def test_the_special_relations_of_the_hierarchy() -> None:
    assert issubclass(ActivationError, DefinitionError)
    assert issubclass(ReleaseError, ExceptionGroup)
    assert issubclass(MissingInstanceError, LookupError)
    assert not issubclass(PlanningError, DefinitionError)
    assert not issubclass(ProvisioningError, DefinitionError)


def test_every_error_is_importable_from_the_errors_module_and_from_the_package() -> None:
    for name in errors.__all__:
        assert getattr(errors, name) is getattr(izumi.distage, name), name
    assert set(errors.__all__) <= set(izumi.distage.__all__)


def test_the_package_exports_what_exists() -> None:
    for name in izumi.distage.__all__:
        assert hasattr(izumi.distage, name), name
    assert list(izumi.distage.__all__) == sorted(izumi.distage.__all__)


# ---- issues ----


def test_issue_kinds_are_rendered_in_words() -> None:
    assert [str(kind) for kind in IssueKind] == [
        "missing binding",
        "conflicting bindings",
        "condition on an unset axis",
        "modification without a binding",
        "dependency cycle",
    ]


def test_a_missing_binding_names_the_path_and_who_needs_the_key() -> None:
    rendered = str(issue(IssueKind.MISSING_BINDING, path=(A, B, C), bindings=(make("b", 3),)))
    assert rendered == (
        "missing binding: int@c\n"
        "    path: int@a -> int@b -> int@c\n"
        "    needed by:\n"
        "        make int@b := value (app/definitions.py:3)"
    )


def test_a_root_that_is_missing_has_neither_path_nor_bindings() -> None:
    assert str(issue(IssueKind.MISSING_BINDING, path=(C,))) == "missing binding: int@c"
    assert str(issue(IssueKind.MISSING_BINDING)) == "missing binding: int@c"


def test_conflicting_bindings_list_the_candidates() -> None:
    rendered = str(
        issue(IssueKind.CONFLICTING_BINDINGS, path=(A, C), bindings=(make("c", 5), make("c", 9)))
    )
    assert rendered == (
        "conflicting bindings: int@c\n"
        "    path: int@a -> int@c\n"
        "    candidates:\n"
        "        make int@c := value (app/definitions.py:5)\n"
        "        make int@c := value (app/definitions.py:9)"
    )


def test_an_unset_axis_is_named() -> None:
    rendered = str(issue(IssueKind.UNSET_AXIS, path=(A, C), bindings=(make("c", 5),), axis=Repo))
    assert rendered == (
        "condition on an unset axis: int@c\n"
        "    path: int@a -> int@c\n"
        "    axis without a choice: repo\n"
        "    conditional:\n"
        "        make int@c := value (app/definitions.py:5)"
    )


def test_a_modification_without_a_binding_lists_the_modifications() -> None:
    rendered = str(issue(IssueKind.MODIFICATION_WITHOUT_BINDING, bindings=(make("c", 5),)))
    assert rendered == (
        "modification without a binding: int@c\n"
        "    modifications:\n"
        "        make int@c := value (app/definitions.py:5)"
    )


def test_a_dependency_cycle_is_closed_in_its_rendering() -> None:
    rendered = str(
        issue(IssueKind.DEPENDENCY_CYCLE, path=(A, C), bindings=(make("c", 5),), cycle=(C, B))
    )
    assert rendered == (
        "dependency cycle: int@c\n"
        "    path: int@a -> int@c\n"
        "    cycle: int@c -> int@b -> int@c\n"
        "    bindings:\n"
        "        make int@c := value (app/definitions.py:5)"
    )


def test_an_issue_is_an_immutable_value_with_the_fields_of_its_kind() -> None:
    one = issue(IssueKind.MISSING_BINDING, path=(A, C))
    assert one == issue(IssueKind.MISSING_BINDING, path=(A, C))
    with pytest.raises(dataclasses.FrozenInstanceError):
        untyped(one).key = A
    with pytest.raises(AssertionError, match="exactly an UNSET_AXIS issue names an axis"):
        issue(IssueKind.MISSING_BINDING, axis=Repo)
    with pytest.raises(AssertionError, match="exactly an UNSET_AXIS issue names an axis"):
        issue(IssueKind.UNSET_AXIS)
    with pytest.raises(AssertionError, match="exactly a DEPENDENCY_CYCLE issue lists a cycle"):
        issue(IssueKind.DEPENDENCY_CYCLE)


# ---- the errors that carry data ----


def test_a_planning_error_lists_every_issue_under_the_activation() -> None:
    issues = (issue(IssueKind.MISSING_BINDING), issue(IssueKind.CONFLICTING_BINDINGS))
    error = PlanningError(Activation(Repo.Prod), [A], issues)
    assert error.activation == Activation(Repo.Prod)
    assert error.roots == (A,) and error.issues == issues
    assert str(error) == (
        "planning failed under the activation repo:prod: 2 issues\n\n"
        "missing binding: int@c\n\n"
        "conflicting bindings: int@c"
    )
    single = PlanningError(Activation.empty(), [], issues[:1])
    assert str(single).startswith("planning failed under the activation (empty): 1 issue\n\n")
    with pytest.raises(AssertionError):
        PlanningError(Activation.empty(), [], [])


def test_a_provisioning_error_names_the_key_the_provider_and_the_position() -> None:
    def build() -> int:
        raise NotImplementedError

    name = Functoid.of(build).name
    by_functoid = ProvisioningError(C, make("c", 5, FunctoidImpl(Functoid.of(build))), "boom", None)
    assert str(by_functoid) == f"cannot make int@c with {name} (app/definitions.py:5): boom"
    assert by_functoid.key == C and by_functoid.cleanup is None
    assert by_functoid.binding is not None and by_functoid.binding.origin.line == 5

    by_resource = ProvisioningError(
        C, make("c", 6, ResourceImpl(Lifecycle.from_factory(build))), "boom", None
    )
    assert str(by_resource) == f"cannot make int@c with {name} (app/definitions.py:6): boom"
    assert str(ProvisioningError(C, make("c", 7), "boom", None)) == (
        "cannot make int@c (app/definitions.py:7): boom"
    )
    assert str(ProvisioningError(C, None, "interrupted", None)) == "cannot make int@c: interrupted"


def test_a_provisioning_error_reports_a_failed_cleanup() -> None:
    cleanup = ReleaseError("2 release functions failed", [ValueError("x"), KeyError("y")])
    error = ProvisioningError(C, None, "boom", cleanup)
    assert error.cleanup is cleanup
    assert str(error) == (
        "cannot make int@c: boom; releasing what had been acquired also failed: "
        "2 release functions failed (2 sub-exceptions)"
    )


def test_a_release_error_is_a_group_of_the_failures() -> None:
    failures = [ValueError("x"), KeyError("y")]
    error = ReleaseError("release failed", failures)
    assert error.exceptions == tuple(failures)
    assert error.message == "release failed"
    try:
        raise error
    except* ValueError as group:
        assert group.exceptions == (failures[0],)
    except* KeyError as group:
        assert group.exceptions == (failures[1],)


def test_a_missing_instance_error_names_the_key() -> None:
    error = MissingInstanceError(C)
    assert error.key == C
    assert str(error) == "no instance of int@c"
    with pytest.raises(LookupError):
        raise error


# ---- corrections after the review ----


def test_an_issue_takes_snapshots_of_its_containers() -> None:
    path, bindings, cycle = [A, C], [make("c", 1)], [C, B]
    one = Issue(
        IssueKind.DEPENDENCY_CYCLE, C, untyped(path), untyped(bindings), None, untyped(cycle)
    )
    path.append(B)
    bindings.clear()
    cycle.clear()
    assert one.path == (A, C) and isinstance(one.path, tuple)
    assert len(one.bindings) == 1 and isinstance(one.bindings, tuple)
    assert one.cycle == (C, B) and isinstance(one.cycle, tuple)


def test_a_forged_kind_of_an_issue_or_implementation_fails_at_once() -> None:
    forged = Issue(untyped("forged"), C, (), (make("c", 1),), None, ())
    with pytest.raises(AssertionError):
        str(forged)
    forged_binding = Binding(
        C,
        BindingKind.MAKE,
        frozenset(),
        untyped("forged"),
        Origin("/src/app/definitions.py", 1),
        (),
    )
    with pytest.raises(AssertionError):
        ProvisioningError(C, forged_binding, "boom", None)


def roundtrip[E: BaseException](error: E) -> E:
    copy = pickle.loads(pickle.dumps(error))
    assert type(copy) is type(error)
    assert isinstance(copy, type(error))
    assert str(copy) == str(error)
    assert repr(copy.args) == repr(error.args)
    return copy


def test_every_error_survives_pickling_with_its_type_message_and_attributes() -> None:
    origin = Origin("/src/app/definitions.py", 3)

    definition = roundtrip(DefinitionError(["first", "second"], origin=origin, key=A))
    assert (definition.problems, definition.origin, definition.key) == (
        ("first", "second"),
        origin,
        A,
    )
    bare = roundtrip(DefinitionError(["only"], origin=None, key=None))
    assert (bare.problems, bare.origin, bare.key) == (("only",), None, None)

    activation = roundtrip(ActivationError(["bad choice"], origin=origin, key=None))
    assert (activation.problems, activation.origin) == (("bad choice",), origin)
    assert str(activation) == "app/definitions.py:3: invalid activation: bad choice"

    issues = (issue(IssueKind.MISSING_BINDING, path=(A, C)), issue(IssueKind.UNSET_AXIS, axis=Repo))
    planning = roundtrip(PlanningError(Activation(Repo.Prod), [A, B], issues))
    assert planning.activation == Activation(Repo.Prod)
    assert planning.roots == (A, B) and planning.issues == issues

    cleanup = ReleaseError("release failed", [ValueError("x"), KeyError("y")])
    released = roundtrip(cleanup)
    assert [repr(failure) for failure in released.exceptions] == [
        "ValueError('x')",
        "KeyError('y')",
    ]
    assert released.message == "release failed"

    provisioning = roundtrip(ProvisioningError(C, None, "boom", cleanup))
    assert provisioning.key == C and provisioning.binding is None
    assert isinstance(provisioning.cleanup, ReleaseError)
    assert str(provisioning.cleanup) == str(cleanup)

    missing = roundtrip(MissingInstanceError(C))
    assert missing.key == C

    failure = Failure(issues[0], Activation(Repo.Prod), Activation(Repo.Prod), 2)
    report = Report((failure,), (), False, 3, False)
    verification = roundtrip(VerificationError(report))
    assert verification.report == report and str(verification) == str(report)

    for plain in (
        DistageError("base"),
        LocatorClosedError("closed"),
        FactoryArgumentError("arguments"),
        SubcontextError("local"),
    ):
        roundtrip(plain)


def test_notes_of_an_error_survive_pickling() -> None:
    error = DefinitionError(["wrong"], origin=None, key=None)
    error.add_note("while reading the module")
    assert roundtrip(error).__notes__ == ["while reading the module"]
