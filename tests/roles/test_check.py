"""
`RoleAppMain.check`: every role under every activation, without running anything. The
counterpart of upstream's PlanCheck; ported from the tests of the Go launcher.
"""

import pytest

from izumi.distage import (
    Activation,
    DefinitionError,
    DIKey,
    Functoid,
    IssueKind,
    ModuleDef,
    VerificationError,
    cli,
)
from izumi.distage.roles import BUNDLED_ROLES, RoleAppMain
from izumi.distage.roles.bundled import AllRoles
from tests.roles.support import (
    SYNC,
    Journal,
    Region,
    Repo,
    SyncTask,
    World,
    declare_task,
    s,
    service_key,
)


def checked_app(journal: Journal) -> RoleAppMain:
    """An application with a defect that shows only with the production repository: nothing
    binds the DSN."""
    module = ModuleDef()
    module.include(BUNDLED_ROLES)

    def postgres(dsn: str) -> str:
        journal.add("constructed the repository")
        return f"postgres at {dsn}"

    module.make(str).named("repo").tagged(Repo.Prod).using().functoid(
        Functoid.of(postgres).annotate_arg("dsn", "dsn")
    )
    module.make(str).named("repo").tagged(Repo.Dummy).using().value("memory")
    module.make(str).named("world").tagged(World.Real).using().value("internet")
    module.make(str).named("world").tagged(World.Mock).using().value("fake")
    SYNC.service(module, journal, "api", s("repo"))
    SYNC.task(module, journal, "report", s("world"))
    SYNC.task(module, journal, "plain")
    return RoleAppMain(module, name="checked")


def test_check_reports_the_counterexample_of_a_broken_variant() -> None:
    journal = Journal()
    app = checked_app(journal)

    report = app.check()

    assert not report.ok and not report.incomplete
    (failure,) = report.failures
    assert failure.issue.kind is IssueKind.MISSING_BINDING
    assert failure.issue.key == s("dsn")
    assert failure.under == Activation(Repo.Prod)
    assert Repo.Prod in failure.counterexample.choices
    # the counterexample is a complete activation
    assert failure.counterexample.axes() == {Repo, World}
    # the path starts at a role: at the service, or at the set of all services that :all-roles needs
    assert failure.issue.path[-2:] == (s("repo"), s("dsn"))
    assert failure.issue.path[0] in (service_key("api"), DIKey.of(AllRoles))
    with pytest.raises(VerificationError, match="missing binding: str@dsn"):
        report.raise_if_failed()
    # nothing was constructed and no role ran
    assert journal.events == []


def test_check_passes_when_the_defect_is_excluded_or_not_selected() -> None:
    journal = Journal()
    app = checked_app(journal)

    assert app.check(exclude_activations="repo:prod").ok
    # empty parts and spaces
    assert app.check(exclude_activations=" | repo:prod |  | world:mock repo:dummy | ").ok
    # only roles without the defect
    assert app.check(roles="report plain help").ok
    # role names with their colons
    assert app.check(roles=":report :plain").ok
    # all roles but the defective ones
    assert app.check(roles="* -api -all-roles").ok
    # the DSN comes from outside
    assert app.check(provided=[s("dsn")]).ok
    # an asterisk and an exclusion
    assert app.check(
        roles="*", exclude_activations="repo:prod world:real | repo:prod world:mock"
    ).ok
    # several spaces between the names
    assert app.check(roles="  report    plain  ").ok
    # nothing at all stands for every role
    assert not app.check(roles="").ok
    assert journal.events == []


def test_an_exclusion_of_several_choices_forbids_their_combination_only() -> None:
    app = checked_app(Journal())

    narrow = app.check(exclude_activations="repo:prod world:mock")

    (failure,) = narrow.failures
    assert failure.counterexample == Activation(Repo.Prod, World.Real)


def test_the_set_of_all_services_is_a_way_to_the_defect_too() -> None:
    report = checked_app(Journal()).check(roles="all-roles")

    (failure,) = report.failures
    assert failure.issue.key == s("dsn")


def test_check_passes_the_options_of_verification_on() -> None:
    app = checked_app(Journal())

    assert app.check(budget=1).incomplete
    with pytest.raises(ValueError, match="budget"):
        app.check(budget=0)


def test_check_refuses_what_it_cannot_understand() -> None:
    journal = Journal()
    app = checked_app(journal)
    all_but_all = "* -api -report -plain -help -all-tasks -all-roles"
    selections = {
        "nope report nix": 'unknown roles in the selection "nope report nix": nope, nix',
        "* -nope": 'unknown roles in the selection "* -nope": nope',
        "* report": 'invalid role selection "* report"; the syntax is "*" for all roles',
        "report -api": 'invalid role selection "report -api"',
        "-api": 'invalid role selection "-api"',
        "* -": 'invalid role selection "* -"',
        "report *": 'invalid role selection "report *"',
        all_but_all: f'the selection "{all_but_all}" leaves no role to check',
    }
    for selection, problem in selections.items():
        with pytest.raises(DefinitionError) as raised:
            app.check(roles=selection)
        assert problem in str(raised.value), selection
        assert str(raised.value).startswith("roles/test_check.py:"), selection
    exclusions = {
        "repo:prod | mode:test": 'the excluded activation "mode:test": unknown axis "mode"',
        "repo": 'the excluded activation "repo": invalid axis choice "repo"',
        "repo:staging": 'the excluded activation "repo:staging": unknown choice "staging"',
        "repo:prod repo:dummy": (
            'the excluded activation "repo:prod repo:dummy": conflicting choices'
        ),
    }
    for exclusion, problem in exclusions.items():
        with pytest.raises(DefinitionError) as raised:
            app.check(exclude_activations=exclusion)
        assert problem in str(raised.value), exclusion

    with pytest.raises(DefinitionError) as raised:
        app.check(roles="nope")
    listed = "Available roles:\n[ ] all-roles, service AllRoles, defined at roles/bundled.py:"
    assert listed in str(raised.value)
    assert journal.events == []


def test_check_refuses_mistakes_in_the_declaration_of_roles() -> None:
    journal = Journal()
    clash = ModuleDef()
    SYNC.task(clash, journal, "a")
    declare_task(clash, SyncTask(journal, "other", None), "a")
    clash.make(int).using().value(1)
    # one id, two keys
    twice = ModuleDef()
    SYNC.task(twice, journal, "a")
    SYNC.service(twice, journal, "a")
    with pytest.raises(DefinitionError, match='role name clash: "a"'):
        RoleAppMain(twice).check()
    # one key under one id, defined twice, is a role with two bindings: planning decides
    assert not RoleAppMain(clash).check().ok

    none = ModuleDef()
    none.make(int).using().value(1)
    with pytest.raises(DefinitionError) as raised:
        RoleAppMain(none).check()
    assert "leaves no role to check\n\nthe application declares no roles" in str(raised.value)
    assert journal.events == []


def test_check_finds_bindings_of_a_role_that_are_never_used() -> None:
    journal = Journal()
    module = ModuleDef()
    declare_task(module, SyncTask(journal, "default", None), "r")
    declare_task(module, SyncTask(journal, "prod", None), "r", tags=[Repo.Prod])
    declare_task(module, SyncTask(journal, "dummy", None), "r", tags=[Repo.Dummy])
    app = RoleAppMain(module)

    report = app.check()

    assert not report.ok and report.failures == ()
    (unused,) = report.unused
    assert unused.tags == frozenset()
    allowed = app.check(allow_unused=True)
    assert allowed.ok and len(allowed.unused) == 1


def test_what_the_launcher_provides_and_no_role_uses_is_not_an_unused_binding() -> None:
    journal = Journal()
    module = ModuleDef()
    module.include(BUNDLED_ROLES)
    SYNC.task(module, journal, "t")
    SYNC.service(module, journal, "s")

    report = RoleAppMain(module).check()

    assert report.ok and report.unused == () and report.examined > 0


def test_the_default_activation_and_the_required_roles_play_no_part_in_a_check() -> None:
    app = checked_app(Journal())
    restricted = RoleAppMain(
        app.module,
        default_activation=Activation(Repo.Dummy),
        required_roles=[cli.RoleArgs("plain", cli.EntrypointArgs.EMPTY)],
    )

    assert restricted.check().failures == app.check().failures
    assert len(restricted.check().failures) == 1


def test_exclusions_match_axes_and_choices_whatever_the_case_on_either_side() -> None:
    # an application that has no storage in one of its regions
    journal = Journal()
    module = ModuleDef()
    module.make(str).named("storage").tagged(Region.EuWest).using().value("eu")
    SYNC.task(module, journal, "t", s("storage"))
    app = RoleAppMain(module)

    (failure,) = app.check().failures
    assert failure.under == Activation(Region.UsEast)
    for spelling in ("dataregion:useast", "DATAREGION:USEAST", "DataRegion:UsEast"):
        assert app.check(exclude_activations=spelling).ok, spelling
    assert not app.check(exclude_activations="dataregion:euwest").ok
    with pytest.raises(DefinitionError, match='unknown choice "apsouth" of the axis "DataRegion"'):
        app.check(exclude_activations="dataregion:apsouth")
