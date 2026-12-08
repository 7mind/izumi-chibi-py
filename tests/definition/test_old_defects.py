"""
The remaining defects of version 0.1.8, as tests: each case is named after its identifier in the
review of that version. The file has no ``from __future__ import annotations``: string
annotations are written out where a case needs them.
"""

import dataclasses
import enum
import gc
import sys
import time
import types
import typing
from collections.abc import Callable
from typing import Annotated, Optional, Union

import pytest

from izumi.distage import (
    Activation,
    ActivationError,
    Axis,
    Binding,
    DefinitionError,
    DIKey,
    Functoid,
    Injector,
    IssueKind,
    Module,
    ModuleDef,
    Passing,
    PlannerInput,
    PlanningError,
    Roots,
    StandardAxis,
    Subcontext,
)
from tests.definition.support import here, untyped

Mode = StandardAxis.Mode
Repo = StandardAxis.Repo


def differ(left: object, right: object) -> bool:
    """Compare two values whose types a type checker knows to be disjoint."""
    return left != right


def produced[T](module: ModuleDef, root: type[T], activation: Activation | None = None) -> T:
    """Plan `module` for `root`, produce it and return the component."""
    chosen = Activation.empty() if activation is None else activation
    injector = Injector()
    plan = injector.plan(PlannerInput([module], Roots.target(root), chosen))
    with injector.produce(plan) as locator:
        return locator.get(root)


class Db:
    pass


class ProdDb(Db):
    pass


class TestDb(Db):
    __test__ = False


# ---- §4.1: the selection of bindings ----


class First(Axis):
    One = enum.auto()
    Two = enum.auto()


class Second(Axis):
    One = enum.auto()
    Two = enum.auto()


def test_a3_a_choice_of_another_axis_with_the_same_name_does_not_satisfy_a_tag() -> None:
    assert differ(Mode.Prod, Repo.Prod)
    activation = Activation(Mode.Prod)
    assert activation.choice_of(Mode) is Mode.Prod
    assert activation.choice_of(Repo) is None
    module = ModuleDef()
    module.make(Db).tagged(Repo.Prod).using().type(ProdDb)
    module.make(Db).tagged(Repo.Dummy).using().type(TestDb)
    injector = Injector()
    # Repo is not chosen, so neither binding is selected by the choice Mode.Prod
    with pytest.raises(PlanningError) as raised:
        injector.plan(PlannerInput([module], Roots.target(Db), activation))
    assert [issue.kind for issue in raised.value.issues] == [IssueKind.CONFLICTING_BINDINGS]
    chosen = activation.with_choices(Repo.Prod)
    assert type(produced(module, Db, chosen)) is ProdDb


def test_a6_a_tag_that_is_not_an_axis_choice_is_refused_at_the_call() -> None:
    for tag in ("prod", Mode, 1, None):
        module = ModuleDef()
        line = here(1)
        with pytest.raises(DefinitionError) as raised:
            module.make(Db).tagged(untyped(tag)).using().type(ProdDb)
        assert raised.value.origin is not None
        assert raised.value.origin.file == __file__ and raised.value.origin.line == line + 1
    assert not hasattr(sys.modules["izumi.distage"], "Tag")


def test_a8_choices_with_the_same_names_on_different_axes_are_different() -> None:
    assert differ(First.One, Second.One) and differ(First.Two, Second.Two)
    assert First.One.choice_name == Second.One.choice_name
    assert Activation(First.One) != Activation(Second.One)
    both = Activation(First.One, Second.Two)
    assert both.choice_of(First) is First.One
    assert both.choice_of(Second) is Second.Two
    assert both.axes() == {First, Second}
    # a binding for the choice of one axis is not selected by the choice of the other
    module = ModuleDef()
    module.make(Db).tagged(First.One).using().type(ProdDb)
    module.make(Db).tagged(First.Two).using().type(TestDb)
    assert type(produced(module, Db, Activation(Second.One, First.One))) is ProdDb
    assert type(produced(module, Db, Activation(Second.One, First.Two))) is TestDb
    with pytest.raises(PlanningError):
        Injector().plan(PlannerInput([module], Roots.target(Db), Activation(Second.One)))


def test_a9_an_activation_with_a_foreign_choice_is_refused() -> None:
    # the old call `Activation({Mode: Repo.Dummy})` has no counterpart: a choice carries its axis
    with pytest.raises(ActivationError, match="is not a choice"):
        Activation(untyped({Mode: Repo.Dummy}))
    with pytest.raises(ActivationError):
        Activation(untyped(Repo.Dummy.value))
    with pytest.raises(ActivationError):
        Activation(Mode.Prod, Mode.Test)
    assert Activation(Mode.Prod, Mode.Prod) == Activation(Mode.Prod)


def test_a10_an_activation_with_an_unknown_keyword_is_refused() -> None:
    constructor = typing.cast(Callable[..., Activation], Activation)
    with pytest.raises(TypeError, match="Whatever"):
        constructor(Whatever=Mode.Prod)


# ---- §4.2: planning and introspection ----


def chain(length: int) -> list[type[object]]:
    """Classes `T0`, `T1`, ...: each needs the one before it."""
    classes: list[type[object]] = []
    for number in range(length):
        if not classes:
            classes.append(type(f"T{number}", (), {}))
            continue

        def init(self: object, previous: object) -> None:
            self.previous = previous  # type: ignore[attr-defined]  # a class made at run time

        init.__annotations__ = {"previous": classes[-1]}
        classes.append(type(f"T{number}", (), {"__init__": init}))
    return classes


SHORT_CHAIN = 1_000
LONG_CHAIN = 4_000
# Linear work grows by the ratio of the lengths (4); quadratic work by its square (16).
# The old code was at 11 on this pair.
LINEAR_BOUND = 8
# Durations of a few milliseconds are disturbed by whatever else the machine and the interpreter
# do, and a disturbance only ever adds. So each length is judged by the shortest of many
# durations, taken in turns with the other length and without the garbage collector; and before
# the work is called superlinear, further batches get the chance to find a shorter one.
SAMPLES_IN_A_BATCH = 15
BATCHES = 4


def producing(length: int) -> Callable[[], float]:
    """Plan a chain once; return what produces and closes it once and tells how long that took."""
    classes = chain(length)
    module = ModuleDef()
    for cls in classes:
        module.make(cls).using().type(cls)
    injector = Injector()
    plan = injector.plan(PlannerInput([module], Roots.target(classes[-1])))

    def produce_time() -> float:
        started = time.perf_counter()
        injector.produce(plan).close()
        return time.perf_counter() - started

    return produce_time


def test_b6_producing_is_linear_in_the_number_of_bindings() -> None:
    short, long = producing(SHORT_CHAIN), producing(LONG_CHAIN)
    shortest_short = shortest_long = float("inf")
    gc.collect()
    gc.disable()
    try:
        for _ in range(BATCHES):
            for _ in range(SAMPLES_IN_A_BATCH):
                shortest_short = min(shortest_short, short())
                shortest_long = min(shortest_long, long())
            if shortest_long / shortest_short < LINEAR_BOUND:
                return
    finally:
        gc.enable()
    raise AssertionError(
        f"producing {LONG_CHAIN} keys takes {shortest_long / shortest_short:.1f} times as long as "
        f"producing {SHORT_CHAIN} keys ({shortest_long:.4f} s against {shortest_short:.4f} s, the "
        f"shortest of {BATCHES * SAMPLES_IN_A_BATCH} each); linear work stays below {LINEAR_BOUND}"
    )


def test_b8a_an_unannotated_required_parameter_is_refused_at_the_definition() -> None:
    class Dep:
        pass

    class Unannotated:
        def __init__(self, x, dep: Dep) -> None:
            self.x, self.dep = x, dep

    module = ModuleDef()
    line = here(1)
    with pytest.raises(DefinitionError, match=r"Unannotated.*'x'|'x'.*Unannotated") as raised:
        module.make(Unannotated).using().type(Unannotated)
    assert raised.value.origin is not None
    assert raised.value.origin.file == __file__ and raised.value.origin.line == line + 1


class Cfg:
    def __init__(self, name: str = "default-cfg") -> None:
        self.name = name


class HoldsCfg:
    cfg: Cfg | None


class WithUnion(HoldsCfg):
    def __init__(self, cfg: Cfg | None) -> None:
        self.cfg = cfg


class WithOptional(HoldsCfg):
    def __init__(self, cfg: Optional[Cfg]) -> None:  # noqa: UP045  # the spelling under test
        self.cfg = cfg


class WithOldUnion(HoldsCfg):
    def __init__(self, cfg: Union[Cfg, None]) -> None:  # noqa: UP007  # the spelling under test
        self.cfg = cfg


class WithAnnotatedUnion(HoldsCfg):
    def __init__(self, cfg: Annotated[Cfg | None, "note"]) -> None:
        self.cfg = cfg


OPTIONAL_SPELLINGS: tuple[type[HoldsCfg], ...] = (
    WithUnion,
    WithOptional,
    WithOldUnion,
    WithAnnotatedUnion,
)


def test_b9_optional_and_a_union_with_none_mean_the_same_dependency() -> None:
    expected = DIKey.of(Cfg)
    for cls in OPTIONAL_SPELLINGS:
        (param,) = Functoid.of(cls).params
        assert param.key == expected and param.optional and not param.has_default, cls
        assert Functoid.of(cls).dependencies() == (expected,)
    for cls in OPTIONAL_SPELLINGS:
        absent = ModuleDef()
        absent.make(cls).using().type(cls)
        assert produced(absent, cls).cfg is None
        present = ModuleDef()
        present.make(Cfg).using().value(Cfg("bound-cfg"))
        present.make(cls).using().type(cls)
        got = produced(present, cls).cfg
        assert got is not None and got.name == "bound-cfg"


def test_v1_optional_parameters_behave_the_same_on_every_python_version() -> None:
    # The matrix runs this on 3.12, 3.13 and 3.14, where `X | None` is a `types.UnionType` on
    # the first two and the same `typing.Union` as `Optional[X]` on the last.
    assert not isinstance(
        WithUnion.__init__.__annotations__["cfg"], str
    )  # evaluated, not postponed
    bound = ModuleDef()
    bound.make(Cfg).using().value(Cfg("bound-cfg"))
    seen: list[str | None] = []

    def app_with_default(cfg: Cfg | None = None) -> None:
        seen.append(None if cfg is None else cfg.name)

    def app_with_optional(cfg: Optional[Cfg]) -> None:  # noqa: UP045  # the spelling under test
        seen.append(None if cfg is None else cfg.name)

    def app_with_old_union(cfg: Union[Cfg, None] = None) -> None:  # noqa: UP007  # likewise
        seen.append(None if cfg is None else cfg.name)

    for app in (app_with_default, app_with_optional, app_with_old_union):
        params = Functoid.of(app).params
        assert [(p.key, p.optional) for p in params] == [(DIKey.of(Cfg), True)]
        Injector().produce_run(PlannerInput([bound], Roots.empty()), app)
    assert seen == ["bound-cfg"] * 3
    unbound = ModuleDef()
    seen.clear()
    for app in (app_with_default, app_with_optional, app_with_old_union):
        Injector().produce_run(PlannerInput([unbound], Roots.empty()), app)
    assert seen == [None] * 3


FUTURE_MODULE = """
from __future__ import annotations


class Database:
    pass


class Service:
    def __init__(self, database: Database, *, tag: Tag) -> None:
        self.database = database
        self.tag = tag


class Tag:
    pass
"""


def test_b10_classes_of_a_module_with_postponed_annotations_are_injected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = "tests_definition_old_defects_future"
    future = types.ModuleType(name)
    monkeypatch.setitem(sys.modules, name, future)
    exec(compile(FUTURE_MODULE, f"{name}.py", "exec"), future.__dict__)
    module = ModuleDef()
    for cls in (future.Database, future.Tag, future.Service):
        module.make(cls).using().type(cls)
    service = produced(module, future.Service)
    assert isinstance(service.database, future.Database)
    assert isinstance(service.tag, future.Tag)


def test_b10b_an_unresolvable_annotation_is_refused_at_the_definition() -> None:
    class Unresolvable:
        def __init__(self, dep: "Nowhere") -> None:  # type: ignore[name-defined]  # noqa: F821, UP037
            self.dep = dep

    module = ModuleDef()
    line = here(1)
    with pytest.raises(DefinitionError, match=r"'dep'.*Nowhere|Nowhere.*'dep'") as raised:
        module.make(Unresolvable).using().type(Unresolvable)
    assert raised.value.origin is not None
    assert raised.value.origin.file == __file__ and raised.value.origin.line == line + 1


class NeedsNamesOfTheOldTests:
    """The three names that the old code replaced by classes of its own: none of them exists here."""

    def __init__(self, b: "B") -> None:  # type: ignore[name-defined]  # noqa: F821, UP037
        self.b = b


class NeedsMissingService:
    def __init__(self, a: "A", service: "MissingService") -> None:  # type: ignore[name-defined]  # noqa: F821, UP037
        self.a, self.service = a, service


class NeedsLater:
    def __init__(self, later: "Later") -> None:
        self.later = later


class Later:
    pass


def test_b10c_a_forward_reference_is_resolved_or_refused_never_replaced_by_a_made_up_class() -> (
    None
):
    with pytest.raises(DefinitionError, match="name 'B' is not defined"):
        ModuleDef().make(NeedsNamesOfTheOldTests).using().type(NeedsNamesOfTheOldTests)
    with pytest.raises(DefinitionError) as raised:
        ModuleDef().make(NeedsMissingService).using().type(NeedsMissingService)
    assert len(raised.value.problems) == 2
    assert "name 'A' is not defined" in raised.value.problems[0]
    assert "name 'MissingService' is not defined" in raised.value.problems[1]
    module = ModuleDef()
    # a name that does exist is resolved, whatever its position in the file
    (param,) = Functoid.of(NeedsLater).params
    assert param.key == DIKey.of(Later)
    module.make(Later).using().type(Later)
    module.make(NeedsLater).using().type(NeedsLater)
    assert isinstance(produced(module, NeedsLater).later, Later)
    assert "izumi.distage.introspection" not in sys.modules


@dataclasses.dataclass
class Derived:
    name: str
    derived: int = dataclasses.field(init=False)

    def __post_init__(self) -> None:
        self.derived = len(self.name)


@dataclasses.dataclass
class DerivedWithDefault:
    name: str
    derived: int = dataclasses.field(init=False, default=0)


def test_b11b_a_dataclass_field_that_is_not_an_init_parameter_is_not_a_dependency() -> None:
    assert [p.name for p in Functoid.of(Derived).params] == ["name"]
    assert [p.name for p in Functoid.of(DerivedWithDefault).params] == ["name"]
    module = ModuleDef()
    module.make(str).using().value("name")
    module.make(Derived).using().type(Derived)
    module.make(DerivedWithDefault).using().type(DerivedWithDefault)
    # `int` is bound nowhere: the field `derived` is not looked up
    assert produced(module, Derived).derived == len("name")
    assert produced(module, DerivedWithDefault).derived == 0


class KeywordOnly:
    def __init__(self, *, dep: Db, other: Cfg) -> None:
        self.dep, self.other = dep, other


def test_b12_keyword_only_parameters_are_injected_by_name() -> None:
    assert [(p.name, p.passing) for p in Functoid.of(KeywordOnly).params] == [
        ("dep", Passing.KEYWORD),
        ("other", Passing.KEYWORD),
    ]
    module = ModuleDef()
    module.make(Db).using().type(ProdDb)
    module.make(Cfg).using().value(Cfg("c"))
    module.make(KeywordOnly).using().type(KeywordOnly)
    got = produced(module, KeywordOnly)
    assert isinstance(got.dep, ProdDb) and got.other.name == "c"


def test_b18_a_binding_is_hashable_and_immutable() -> None:
    module = ModuleDef()
    module.make(Db).using().type(ProdDb)
    module.many(Cfg).add_value(Cfg())
    frozen = module.freeze()
    assert len(frozen.bindings) == 3
    assert len({hash(binding) for binding in frozen.bindings}) == 3
    assert set(frozen.bindings) == set(frozen.bindings)
    binding = frozen.bindings[0]
    assert isinstance(binding, Binding)
    for field in ("key", "tags", "implementation", "origin"):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(binding, field, None)
    assert hash(frozen) == hash(Module(frozen.bindings))


def test_b19_a_frozen_module_does_not_change_when_its_builder_does() -> None:
    # `ModuleDef` is the builder of the specification; what it freezes is the value.
    module = ModuleDef()
    module.make(Db).using().type(ProdDb)
    first = module.freeze()
    module.make(Cfg).using().value(Cfg())
    second = module.freeze()
    assert len(first.bindings) == 1 and len(second.bindings) == 2
    assert second.bindings[:1] == first.bindings
    assert module.freeze().bindings == second.bindings  # nothing changed between the two calls
    with pytest.raises(dataclasses.FrozenInstanceError):
        untyped(first).bindings = ()
    assert (first + second).bindings == first.bindings + second.bindings[1:]
    assert first.bindings == (second.bindings[0],)


def test_b20_an_unfinished_definition_is_reported_with_its_key_and_position() -> None:
    module = ModuleDef()
    line = here(1)
    module.make(Db).tagged(Mode.Prod)  # no `using()`
    with pytest.raises(DefinitionError, match="Db") as raised:
        module.freeze()
    assert f":{line}:" in str(raised.value) and "using" in str(raised.value)
    # planning reports the same defect, not "root key not found"
    with pytest.raises(DefinitionError, match="Db"):
        Injector().plan(PlannerInput([module], Roots.target(Db)))
    module.make(Db).tagged(Mode.Test).using().type(
        TestDb
    )  # finishing a different one does not help
    with pytest.raises(DefinitionError, match="Db"):
        module.freeze()


# ---- §4.4: subcontexts ----


class Req:
    def __init__(self, number: int = 0) -> None:
        self.number = number


class SubReq(Req):
    pass


class Handler:
    def __init__(self, req: Req) -> None:
        self.req = req


def test_f1_a_subcontext_binding_exists_when_its_definition_was_executed() -> None:
    sub = ModuleDef()
    sub.make(Handler).using().type(Handler)
    module = ModuleDef()
    # the builder is still referenced: nothing may depend on its being collected
    builder = module.make_subcontext(Handler).with_submodule(sub).local_dependency(Req)
    (binding,) = module.freeze().bindings
    assert binding.key == DIKey.of(Subcontext[Handler])
    with Injector().produce(Injector().plan(PlannerInput([module], Roots.everything()))) as locator:
        handler = (
            locator.get(Subcontext[Handler]).provide(Req, Req(7)).produce_run(lambda made: made)
        )
        assert handler.req.number == 7
    del builder


def test_f6_a_value_of_a_subclass_is_given_for_the_declared_key() -> None:
    sub = ModuleDef()
    sub.make(Handler).using().type(Handler)
    module = ModuleDef()
    module.make_subcontext(Handler).with_submodule(sub).local_dependency(Req)
    with Injector().produce(Injector().plan(PlannerInput([module], Roots.everything()))) as locator:
        made = locator.get(Subcontext[Handler]).provide(Req, SubReq(1)).produce_run(lambda h: h)
        assert isinstance(made.req, SubReq)


def test_f6_provide_value_does_not_exist_and_provide_takes_the_declared_key() -> None:
    assert not hasattr(Subcontext, "provide_value")
    assert not hasattr(Subcontext, "provideValue")
    named = ModuleDef()
    sub = ModuleDef()
    sub.make(Handler).using().type(Handler)
    named.make_subcontext(Handler).with_submodule(sub).local_dependency(Req)
    with Injector().produce(Injector().plan(PlannerInput([named], Roots.everything()))) as locator:
        subcontext = locator.get(Subcontext[Handler])
        # the key is what is declared, not `type(value)`: `SubReq` is not a local dependency
        assert subcontext.provide(DIKey.of(Req), SubReq()) is not subcontext
