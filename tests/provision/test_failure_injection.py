"""
The gate of provisioning: a failure injected at every operation of random plans.

Go: TestFailureAtEveryOperation.
"""

import enum
import random
from collections.abc import Callable
from dataclasses import dataclass

from izumi.distage import (
    Activation,
    Axis,
    Binding,
    BindingKind,
    DIKey,
    Injector,
    ModuleDef,
    Plan,
    PlannerInput,
    PlanningError,
    ProvisioningError,
    ReleaseError,
    Roots,
    StepKind,
)
from tests.conformance.model import BindKind, GenOptions, Model, generate
from tests.provision.support import Halt, World, key, make_axis, s

SEED = 5
MODELS = 800
SHAPE = GenOptions(sets=True, mutators=True, max_keys=7, max_axes=2)
# What the test must reach to keep its subject.
PLANS_AT_LEAST = 600
FAILURES_AT_LEAST = 3_000
PLANS_WITH_A_FAILING_RELEASE_AT_LEAST = 100
PLANS_WITH_SEVERAL_FAILING_RELEASES_AT_LEAST = 30


class Failing(enum.Enum):
    NOTHING = enum.auto()
    BY_EXCEPTION = enum.auto()
    BY_INTERRUPT = enum.auto()


class InjectedFailure(Exception):
    pass


class InjectedReleaseFailure(Exception):
    pass


class Rig:
    """
    Drives the providers of a generated module: it numbers their invocations, makes one of them
    fail, and records acquisitions and releases.
    """

    def __init__(self) -> None:
        self.ops = 0
        self.fail_at = -1
        self.failing = Failing.NOTHING
        self.failure: BaseException = InjectedFailure()
        self.fail_release: frozenset[str] = frozenset()
        self.release_failures: dict[str, InjectedReleaseFailure] = {}
        self.events: list[str] = []

    def start(self, fail_at: int, failing: Failing, fail_release: frozenset[str]) -> None:
        self.ops, self.fail_at, self.failing, self.fail_release = 0, fail_at, failing, fail_release
        self.failure = Halt("injected") if failing is Failing.BY_INTERRUPT else InjectedFailure()
        self.release_failures = {}
        self.events = []

    def op(self, id: str) -> None:
        """Called by every provider when it runs."""
        at = self.ops
        self.ops += 1
        if at == self.fail_at and self.failing is not Failing.NOTHING:
            raise self.failure
        self.events.append(f"acq {id}")

    def release(self, id: str) -> None:
        self.events.append(f"rel {id}")
        if id in self.fail_release:
            self.release_failures[id] = InjectedReleaseFailure(f"injected into {id}")
            raise self.release_failures[id]


def holds_resource(id: str) -> bool:
    """Decide, from the id alone, whether a plain binding of the rig is a resource."""
    return id.startswith("b") and sum(map(ord, id)) % 3 != 0


@dataclass(frozen=True, slots=True)
class RigModule:
    module: ModuleDef
    axes: dict[str, type[Axis]]
    keys: dict[str, DIKey[object]]
    ids: dict[Binding, str]


def rig_module(model: Model, rig: Rig, world: World) -> RigModule:
    """
    Build the module of a conformance model whose providers are driven by the rig. The component
    of a key is the id of its binding followed by the ids of its modifications; two thirds of the
    plain bindings are resources.
    """
    axes = {name: make_axis(name, choices) for name, choices in model.axes.items()}
    sets = set(model.sets)

    def key_of(name: str) -> DIKey[object]:
        return key(set[str], name) if name in sets else s(name)

    def making(id: str) -> Callable[[], str]:
        def make() -> str:
            rig.op(id)
            return id

        return make

    def modifying(id: str) -> Callable[[str], str]:
        def modify(component: str) -> str:
            rig.op(id)
            return f"{component}+{id}"

        return modify

    names = {bound.key for bound in model.binds} | set(model.roots)
    names |= {dep for bound in model.binds for dep in bound.deps}
    module = ModuleDef()
    for name in model.sets:
        module.many(str).named(name)
    ids: list[str] = []
    for bound in model.binds:
        id = bound.id
        tags = [axes[tag.axis][tag.value] for tag in bound.tags]
        deps = [key_of(dep) for dep in bound.deps]
        ids.append(id)
        if bound.kind is BindKind.PLAIN and holds_resource(id):
            resource = world.resource(making(id), rig.release, *deps)
            module.make(str).named(bound.key).tagged(*tags).using().from_resource(resource)
        elif bound.kind is BindKind.PLAIN:
            provider = world.provider(making(id)).add_dependency(*deps)
            module.make(str).named(bound.key).tagged(*tags).using().functoid(provider)
        elif bound.kind is BindKind.MUTATOR:
            modifier = world.provider(modifying(id)).add_dependency(*deps)
            module.modify(str).named(bound.key).tagged(*tags).by(modifier)
        else:
            assert bound.kind is BindKind.SET_ELEMENT
            element = world.provider(making(id)).add_dependency(*deps)
            module.many(str).named(bound.key).add_functoid(element).tagged(*tags)
    bindings = [
        binding for binding in module.freeze().bindings if binding.kind is not BindingKind.SET
    ]
    return RigModule(
        module, axes, {name: key_of(name) for name in names}, dict(zip(bindings, ids, strict=True))
    )


def split(events: list[str]) -> tuple[list[str], list[str]]:
    """Separate the acquisitions from the releases, which must all come after them."""
    acquired: list[str] = []
    released: list[str] = []
    for event in events:
        if event.startswith("acq "):
            assert not released, f"an acquisition after a release: {events}"
            acquired.append(event[4:])
        else:
            assert event.startswith("rel ")
            released.append(event[4:])
    return acquired, released


def resources_of(ids: list[str]) -> list[str]:
    return [id for id in ids if holds_resource(id)]


@dataclass(frozen=True, slots=True)
class Operation:
    """One invocation of a provider, as the plan foresees it."""

    id: str
    key: DIKey[object]
    binding: Binding


def operations_of(plan: Plan, built: RigModule) -> list[Operation]:
    return [
        Operation(built.ids[call.binding], step.key, call.binding)
        for step in plan.steps
        for call in step.calls()
    ]


def test_a_failure_at_every_operation_releases_exactly_what_was_acquired(world: World) -> None:
    """
    For random modules and every complete activation under which they can be planned, every
    invocation of a provider is made to fail in turn, by an exception and by an interrupt. Each
    time everything that was acquired before the failure, and nothing else, must be released, in
    the reverse order of acquisition and once; nothing may run after the failure; and the error
    must carry the key and the binding. The same is checked for closing a locator, with a release
    that fails.
    """
    generator = random.Random(SEED)
    injector = Injector()
    plans = failures = with_failing_release = with_several_failing_releases = 0
    for number in range(MODELS):
        model = generate(generator, f"m{number}", SHAPE)
        rig = Rig()
        built = rig_module(model, rig, world)
        roots = Roots.target(*(built.keys[root] for root in model.roots))
        for choices in model.activations(partial=False):
            activation = Activation(*(built.axes[axis][value] for axis, value in choices.items()))
            where = f"model {number} under {activation}"
            try:
                plan = injector.plan(PlannerInput([built.module], roots, activation))
            except PlanningError:
                continue  # not every generated module can be planned under every activation
            plans += 1
            planned = operations_of(plan, built)

            # no failure: what the plan says is what is made, in its order
            rig.start(-1, Failing.NOTHING, frozenset())
            locator = world.produce(injector, plan)
            ran, released = split(rig.events)
            assert released == [], f"{where}: released before close: {rig.events}"
            assert ran == [operation.id for operation in planned], where
            for step in plan.steps:
                ids = [built.ids[call.binding] for call in step.calls()]
                if step.kind is StepKind.SET:
                    assert locator.get(step.key) == set(ids), f"{where}: {step.key}"
                else:
                    assert step.kind is StepKind.MAKE
                    assert locator.get(step.key) == "+".join(ids), f"{where}: {step.key}"
            assert locator.keys() == plan.keys(), where
            total = rig.ops
            held = resources_of(ran)
            # up to three of the releases fail
            fail_release = frozenset(
                generator.sample(held, min(len(held), 1 + generator.randrange(3)))
            )
            with_failing_release += bool(fail_release)
            with_several_failing_releases += len(fail_release) > 1
            rig.fail_release = fail_release
            rig.events = []
            cleanup: ReleaseError | None = None
            try:
                world.close(locator)
            except ReleaseError as failed:
                cleanup = failed
            assert rig.events == [f"rel {id}" for id in reversed(held)], where
            check_cleanup(cleanup, rig, list(reversed(held)), built, where)

            # a failure at every operation
            for fail_at in range(total):
                for failing in (Failing.BY_EXCEPTION, Failing.BY_INTERRUPT):
                    failures += 1
                    there = f"{where}, {failing.name} at {fail_at}"
                    rig.start(fail_at, failing, fail_release)
                    cleanup = None
                    try:
                        world.produce(injector, plan)
                    except ProvisioningError as error:
                        assert failing is Failing.BY_EXCEPTION, there
                        assert error.__cause__ is rig.failure, there
                        assert error.key == planned[fail_at].key, there
                        assert error.binding is planned[fail_at].binding, there
                        cleanup = error.cleanup
                    except Halt as halt:
                        assert failing is Failing.BY_INTERRUPT and halt is rig.failure, there
                        notes = getattr(halt, "__notes__", [])
                        assert len(notes) <= 1, there
                        cleanup = cleanup_of_note(notes, rig)
                    else:
                        raise AssertionError(f"{there}: a locator was produced")
                    acquired, released = split(rig.events)
                    assert acquired == ran[:fail_at], there
                    assert released == list(reversed(resources_of(acquired))), there
                    assert rig.ops == fail_at + 1, f"{there}: something ran after the failure"
                    check_cleanup(cleanup, rig, released, built, there)
    assert plans >= PLANS_AT_LEAST and failures >= FAILURES_AT_LEAST, (plans, failures)
    assert with_failing_release >= PLANS_WITH_A_FAILING_RELEASE_AT_LEAST, with_failing_release
    assert with_several_failing_releases >= PLANS_WITH_SEVERAL_FAILING_RELEASES_AT_LEAST, (
        with_several_failing_releases
    )


def cleanup_of_note(notes: list[str], rig: Rig) -> ReleaseError | None:
    """What an interrupt says about the cleanup: its note stands for the `ReleaseError`."""
    if not notes:
        return None
    prefix = "releasing what had been acquired also failed: "
    assert notes[0].startswith(prefix + "release of str@"), notes
    return ReleaseError(notes[0].removeprefix(prefix), list(rig.release_failures.values()))


def check_cleanup(
    cleanup: ReleaseError | None, rig: Rig, released: list[str], built: RigModule, where: str
) -> None:
    """
    Every release that failed is reported, in the order of the releases, each with a note that
    names its key; nothing is reported when none failed.
    """
    failed = [id for id in released if id in rig.fail_release]
    assert list(rig.release_failures) == failed, where
    if not failed:
        assert cleanup is None, f"{where}: {cleanup!r}"
        return
    assert cleanup is not None, f"{where}: the failures of {failed} were not reported"
    assert list(cleanup.exceptions) == [rig.release_failures[id] for id in failed], where
    owners = {id: binding.key for binding, id in built.ids.items()}
    for id in failed:
        failure = rig.release_failures[id]
        assert failure.__notes__ == [f"raised by the release of {owners[id]}"], where
        text = f"release of {owners[id]}: InjectedReleaseFailure: injected into {id}"
        assert text in str(cleanup), where
