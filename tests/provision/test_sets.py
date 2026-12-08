"""Sets: the component of a set key is the built-in set of its members."""

import pytest

from izumi.distage import (
    Activation,
    Injector,
    ModuleDef,
    PlannerInput,
    ProvisioningError,
    Roots,
)
from tests.provision.support import EMPTY, Journal, Repo, World, here, key, s


class Plugin:
    def __init__(self, name: str) -> None:
        self.name = name


class AuditPlugin(Plugin):
    def __init__(self) -> None:
        super().__init__("audit")


class MetricsPlugin(Plugin):
    def __init__(self) -> None:
        super().__init__("metrics")


def names(plugins: set[Plugin]) -> list[str]:
    return sorted(plugin.name for plugin in plugins)


# Review: G2, G2b.
def test_the_members_from_two_modules_are_all_in_the_set(world: World) -> None:
    first = ModuleDef()
    first.many(Plugin).add_type(AuditPlugin).add_value(Plugin("first"))
    second = ModuleDef()
    second.many(Plugin).add_functoid(world.provider(MetricsPlugin)).add_value(Plugin("second"))
    locator = world.produce(
        Injector(), Injector().plan(PlannerInput([first, second], Roots.target(set[Plugin])))
    )
    plugins = locator.get(set[Plugin])
    assert isinstance(plugins, set)
    assert names(plugins) == ["audit", "first", "metrics", "second"]
    # an element is no component of its own: the set is the only key
    assert locator.keys() == (key(set[Plugin]),)
    assert not locator.has(Plugin) and not locator.has(AuditPlugin)
    world.close(locator)


def test_a_set_takes_the_members_that_the_activation_selects(world: World) -> None:
    module = ModuleDef()
    plugins = module.many(Plugin)
    plugins.add_type(AuditPlugin).tagged(Repo.Prod)
    plugins.add_type(MetricsPlugin).tagged(Repo.Dummy)
    plugins.add_value(Plugin("always"))
    for choice, expected in ((Repo.Prod, ["always", "audit"]), (Repo.Dummy, ["always", "metrics"])):
        locator = world.make(module, Activation(choice), set[Plugin])
        assert names(locator.get(set[Plugin])) == expected
        world.close(locator)


def test_a_reference_makes_the_component_of_another_key_a_member(world: World) -> None:
    journal = Journal()
    module = ModuleDef()
    module.make(AuditPlugin).using().functoid(world.provider(AuditPlugin))
    module.make(Plugin).named("main").using().value(Plugin("main"))
    module.many(Plugin).ref(AuditPlugin).ref(Plugin, "main").add_value(Plugin("own"))
    world.bind_res(module, journal, "a")
    module.many(str).ref(str, "a")
    locator = world.make(module, EMPTY, set[Plugin], set[str])
    plugins = locator.get(set[Plugin])
    assert names(plugins) == ["audit", "main", "own"]
    # the member is the component itself, made once
    assert locator.get(AuditPlugin) in plugins and locator.get(Plugin, "main") in plugins
    assert locator.get(set[str]) == {"a"} and journal.text() == "open a"
    world.close(locator)
    assert journal.text() == "open a,close a"


# Review: G4.
def test_a_weak_reference_is_a_member_only_if_something_else_needs_the_component(
    world: World,
) -> None:
    made: list[str] = []

    def audit() -> AuditPlugin:
        made.append("audit")
        return AuditPlugin()

    def metrics() -> MetricsPlugin:
        made.append("metrics")
        return MetricsPlugin()

    class Dashboard:
        def __init__(self, metrics: MetricsPlugin) -> None:
            self.metrics = metrics

    module = ModuleDef()
    module.make(AuditPlugin).using().functoid(world.provider(audit))
    module.make(MetricsPlugin).using().functoid(world.provider(metrics))
    module.make(Dashboard).using().functoid(world.provider(Dashboard))
    module.many(Plugin).weak(AuditPlugin).weak(MetricsPlugin).add_value(Plugin("own"))

    # nothing else needs either: both are dropped, and neither is made
    alone = world.make(module, EMPTY, set[Plugin])
    assert names(alone.get(set[Plugin])) == ["own"] and made == []
    assert alone.keys() == (key(set[Plugin]),)
    world.close(alone)
    # the dashboard needs the metrics: that reference is retained, by any kind of dependency
    both = world.make(module, EMPTY, set[Plugin], Dashboard)
    assert names(both.get(set[Plugin])) == ["metrics", "own"] and made == ["metrics"]
    assert both.get(Dashboard).metrics in both.get(set[Plugin])
    world.close(both)
    # a root is a need as well
    made.clear()
    rooted = world.make(module, EMPTY, set[Plugin], AuditPlugin)
    assert names(rooted.get(set[Plugin])) == ["audit", "own"] and made == ["audit"]
    world.close(rooted)


# Review: G1.
def test_an_unhashable_member_is_an_error_that_names_the_set_and_the_element(world: World) -> None:
    journal = Journal()

    def unhashable() -> list[str]:
        return ["not", "hashable"]

    module = ModuleDef()
    world.bind_res(module, journal, "a")
    members = module.many(list[str]).named("lists")
    at = here(1)
    members.add_functoid(world.provider(unhashable).add_dependency(s("a")))
    plan = Injector().plan(PlannerInput([module], Roots.target(key(set[list[str]], "lists"))))
    with pytest.raises(ProvisioningError) as raised:
        world.produce(Injector(), plan)
    error = raised.value
    assert error.key == key(set[list[str]], "lists")
    assert error.binding is not None and error.binding.origin.line == at
    assert isinstance(error.__cause__, TypeError)
    text = str(error)
    assert text.startswith("cannot make set[list[str]]@lists with tests.provision.test_sets.")
    # the text of the TypeError differs between the interpreters
    assert (
        f"unhashable (provision/test_sets.py:{at}): its result cannot be a member of a set: "
        "TypeError: "
    ) in text and text.rstrip(")").endswith("unhashable type: 'list'")
    # what was acquired before is released
    assert journal.text() == "open a,close a"


def test_an_unhashable_value_as_a_member_is_the_same_error(world: World) -> None:
    module = ModuleDef()
    at = here(1)
    module.many(dict[str, int]).add_value({"a": 1})
    plan = Injector().plan(PlannerInput([module]))
    with pytest.raises(ProvisioningError) as raised:
        world.produce(Injector(), plan)
    text = str(raised.value)
    assert text.startswith(
        f"cannot make set[dict[str, int]] (provision/test_sets.py:{at}): "
        "its result cannot be a member of a set: TypeError: "
    ) and text.rstrip(")").endswith("unhashable type: 'dict'")


def test_equal_members_are_one_member_and_an_empty_set_is_a_set(world: World) -> None:
    module = ModuleDef()
    module.many(str).add_value("a").add_value("a").add_functoid(world.provider(lambda: "a"))
    module.many(int)
    locator = world.make(module, EMPTY, set[str], set[int])
    assert locator.get(set[str]) == {"a"}
    empty = locator.get(set[int])
    assert empty == set() and isinstance(empty, set)
    # every execution has a set of its own
    again = world.produce(Injector(), locator.plan)
    assert again.get(set[int]) is not empty
    world.close(again)
    world.close(locator)
