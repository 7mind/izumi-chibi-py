"""
One planning problem whose plan is printed: `test_old_defects` runs this module in fresh
interpreter processes and compares what they print.

The problem is the one in which the old planner gave different plans in different processes: two
roots that reach one key, bindings on several axes, sets, and an activation of several choices.
"""

import enum

from izumi.distage import Activation, Axis, Injector, ModuleDef, PlannerInput, PlanningError, Roots
from tests.planner.support import Mode, Repo, World


class Region(Axis):
    Eu = enum.auto()
    Us = enum.auto()


class Db:
    pass


class ProdDb(Db):
    pass


class TestDb(Db):
    __test__ = False


class Svc:
    def __init__(self, db: Db) -> None:
        self.db = db


class Top:
    def __init__(self, svc: Svc, db: Db, names: set[str]) -> None:
        self.parts = (svc, db, names)


class Other:
    def __init__(self, db: Db, svc: Svc) -> None:
        self.parts = (db, svc)


def module() -> ModuleDef:
    definitions = ModuleDef()
    definitions.make(Db).tagged(Mode.Prod).using().type(ProdDb)
    definitions.make(Db).tagged(Mode.Test).using().type(TestDb)
    definitions.make(Db).tagged(Mode.Test, Region.Us, World.Mock).using().type(TestDb)
    definitions.make(Svc).tagged(Mode.Test).using().type(Svc)
    definitions.make(Svc).tagged(Repo.Prod).using().type(Svc)
    definitions.make(Top).using().type(Top)
    definitions.make(Other).using().type(Other)
    names = definitions.many(str)
    for name in ("a", "b", "c"):
        names.add_value(name).tagged(Region.Us, World.Mock, Mode.Test)
    return definitions


def rendered() -> str:
    """The plan for both roots, its graph, and the failure of the same module without choices."""
    injector = Injector()
    roots = Roots.target(Other, Top)
    activation = Activation(World.Mock, Region.Us, Mode.Test, Repo.Dummy)
    plan = injector.plan(PlannerInput([module()], roots, activation))
    try:
        injector.plan(PlannerInput([module()], roots))
    except PlanningError as error:
        failure = str(error)
    else:
        raise AssertionError("planning without choices succeeded")
    report = injector.verify(PlannerInput([module()], roots))
    return "\n".join([str(plan), plan.to_dot(), failure, str(report)])


if __name__ == "__main__":
    print(rendered())
