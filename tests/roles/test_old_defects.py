"""
The defects of the role launcher of version 0.1.8, as tests: each case is named after its
identifier in the review of that version (section 4.4).
"""

import pytest

from izumi.distage import ModuleDef, cli
from izumi.distage.roles import RoleAppError, RoleAppMain, RoleDescriptor, RoleModuleDef, RoleTask
from tests.roles.support import SYNC, Flavour, Journal, launch, must_launch, s


def test_h1_an_unknown_role_fails_the_launch(capsys: pytest.CaptureFixture[str]) -> None:
    journal = Journal()
    module = ModuleDef()
    SYNC.task(module, journal, "known")
    app = RoleAppMain(module)

    # version 0.1.8 printed "Role 'nope' not found.", went on and exited with status 0
    error = launch(app, ":known", ":nope").raised(RoleAppError)
    assert str(error).startswith("unknown roles: nope\n\nAvailable roles:\n[ ] known, task")
    with pytest.raises(SystemExit) as raised:
        app.main([":known", ":nope"])
    assert raised.value.code == 1
    assert capsys.readouterr().err.startswith("unknown roles: nope\n")
    # and the roles that are known do not run either
    assert journal.events == []

    # no role at all is a failure too, not a message and a normal end
    assert isinstance(launch(app).error, RoleAppError)


class Pool:
    """A component that counts how often it is constructed."""

    made = 0

    def __init__(self) -> None:
        type(self).made += 1


class First(RoleTask):
    descriptor = RoleDescriptor("first")

    def __init__(self, pool: Pool) -> None:
        self.pool = pool

    def start(self, args: cli.EntrypointArgs) -> None:
        pass


class Second(RoleTask):
    descriptor = RoleDescriptor("second")

    def __init__(self, pool: Pool) -> None:
        self.pool = pool

    def start(self, args: cli.EntrypointArgs) -> None:
        pass


def test_h2_the_roles_of_a_launch_share_their_components_and_release_them(
    flavour: Flavour, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Pool, "made", 0)
    journal = Journal()
    module = RoleModuleDef()
    module.make_role(First)
    module.make_role(Second)
    module.make(Pool).using().type(Pool)
    flavour.resource(module, journal, "db")
    flavour.task(module, journal, "t1", s("db"))
    flavour.task(module, journal, "t2", s("db"))
    flavour.service(module, journal, "svc", s("db"))

    # version 0.1.8 made a plan and a locator per role, and released nothing
    result = must_launch(RoleAppMain(module), ":first", ":second", ":t1", ":t2", ":svc")

    assert Pool.made == 1
    assert journal.events == [
        "open db",
        "task t1()",
        "task t2()",
        "start svc()",
        "stop svc",
        "close db",
    ]
    # one plan for all the roles of the launch
    assert result.stderr.count("Planning finished") == 1
