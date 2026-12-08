"""Bindings and modules: identity, composition, overriding, validity."""

import dataclasses
import random

import pytest

from izumi.distage import (
    Axis,
    Binding,
    BindingKind,
    DefinitionError,
    DIKey,
    Functoid,
    Lifecycle,
    Module,
    ModuleDef,
    Origin,
    StandardAxis,
)
from izumi.distage.bindings import (
    FactoryImpl,
    FunctoidImpl,
    Implementation,
    RefImpl,
    ResourceImpl,
    SubcontextImpl,
    ValueImpl,
    as_module,
)
from izumi.distage.keys import key_of
from tests.definition.support import untyped

Mode = StandardAxis.Mode
Repo = StandardAxis.Repo
World = StandardAxis.World

FILE = "/src/app/definitions.py"


class Service:
    pass


def key(name: str) -> DIKey[object]:
    return key_of(int, name)


def binding(
    kind: BindingKind,
    name: str,
    *tags: Axis,
    line: int = 1,
    implementation: Implementation | None = None,
    key_form: object = int,
) -> Binding:
    if implementation is None and kind is not BindingKind.SET:
        implementation = ValueImpl(line)
    return Binding(
        key_of(key_form, name), kind, frozenset(tags), implementation, Origin(FILE, line), ()
    )


def make(name: str, *tags: Axis, line: int = 1) -> Binding:
    return binding(BindingKind.MAKE, name, *tags, line=line)


def names(module: Module) -> str:
    return "".join(str(b.key.name) for b in module.bindings)


def same_bindings(left: Module, right: Module) -> bool:
    return len(left.bindings) == len(right.bindings) and all(
        a is b for a, b in zip(left.bindings, right.bindings, strict=True)
    )


# ---- bindings ----


def test_a_binding_is_identified_by_its_definition_not_by_its_content() -> None:
    first, second = make("a"), make("a")
    assert first != second
    assert first == first
    assert len({first, second, first}) == 2


def test_a_binding_is_immutable_and_holds_immutable_containers() -> None:
    one = Binding(
        key("a"), BindingKind.MAKE, frozenset({Repo.Prod}), ValueImpl(1), Origin(FILE, 1), ("x",)
    )
    for attribute in ("key", "kind", "tags", "implementation", "origin", "annotations"):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(one, attribute, None)
    assert isinstance(one.tags, frozenset) and isinstance(one.annotations, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        untyped(ValueImpl(1)).value = 2


def test_exactly_the_declaration_of_a_set_has_no_implementation() -> None:
    with pytest.raises(AssertionError, match="a set binding of int@a has an implementation"):
        Binding(key("a"), BindingKind.SET, frozenset(), ValueImpl(1), Origin(FILE, 1), ())
    for kind in (BindingKind.MAKE, BindingKind.ELEMENT, BindingKind.MODIFY):
        with pytest.raises(AssertionError, match="lacks an implementation"):
            Binding(key("a"), kind, frozenset(), None, Origin(FILE, 1), ())


def test_a_binding_is_rendered_on_one_line() -> None:
    def build(dependency: Service) -> int:
        raise NotImplementedError

    functoid = Functoid.of(build)
    inner = Module((make("inner"),))
    cases: list[tuple[BindingKind, Implementation | None, str]] = [
        (
            BindingKind.MAKE,
            ValueImpl(1),
            "make int@k {mode:test, repo:prod} := value (app/definitions.py:7)",
        ),
        (
            BindingKind.MAKE,
            FunctoidImpl(functoid),
            f"make int@k {{mode:test, repo:prod}} := {functoid.name}(Service) (app/definitions.py:7)",
        ),
        (
            BindingKind.MAKE,
            ResourceImpl(Lifecycle.from_factory(build)),
            f"make int@k {{mode:test, repo:prod}} := resource {functoid.name}(Service) (app/definitions.py:7)",
        ),
        (
            BindingKind.MAKE,
            RefImpl(key("other"), False),
            "make int@k {mode:test, repo:prod} := ref int@other (app/definitions.py:7)",
        ),
        (
            BindingKind.ELEMENT,
            RefImpl(key("other"), True),
            "element int@k {mode:test, repo:prod} := weak ref int@other (app/definitions.py:7)",
        ),
        (
            BindingKind.MAKE,
            FactoryImpl(functoid, int),
            f"make int@k {{mode:test, repo:prod}} := factory {functoid.name}(Service) (app/definitions.py:7)",
        ),
        (
            BindingKind.MAKE,
            SubcontextImpl(inner, (key("l"), key_of(str)), key("r")),
            "make int@k {mode:test, repo:prod} := subcontext of int@r (local: int@l, str) (app/definitions.py:7)",
        ),
        (
            BindingKind.MAKE,
            SubcontextImpl(inner, (), key("r")),
            "make int@k {mode:test, repo:prod} := subcontext of int@r (app/definitions.py:7)",
        ),
        (
            BindingKind.MODIFY,
            FunctoidImpl(functoid),
            f"modify int@k {{mode:test, repo:prod}} := {functoid.name}(Service) (app/definitions.py:7)",
        ),
        (BindingKind.SET, None, "set int@k {mode:test, repo:prod} (app/definitions.py:7)"),
    ]
    for kind, implementation, rendered in cases:
        one = Binding(
            key("k"), kind, frozenset({Repo.Prod, Mode.Test}), implementation, Origin(FILE, 7), ()
        )
        assert str(one) == rendered
    assert str(make("plain", line=3)) == "make int@plain := value (app/definitions.py:3)"


# ---- composition ----


def test_module_of_takes_each_definition_once_at_its_first_position() -> None:
    a, b, c = make("a"), make("b"), make("c")
    base = Module((a,))
    left, right = Module.of(base, Module((b,))), Module.of(Module((c,)), base)
    diamond = Module.of(left, right, Module((a,)))
    assert names(diamond) == "abc"
    assert same_bindings(Module.of(diamond, diamond), diamond)
    assert Module.of() == Module.empty() == Module(())


def test_two_definitions_that_look_the_same_are_two_bindings() -> None:
    assert len(Module.of(Module((make("a"),)), Module((make("a"),))).bindings) == 2


def test_the_constructor_takes_a_repeated_binding_once() -> None:
    a, b = make("a"), make("b")
    assert Module((a, b, a, b, a)).bindings == (a, b)


def test_plus_is_the_module_of_both_in_order() -> None:
    a, b = make("a"), make("b")
    left, right = Module((a,)), Module((b,))
    assert (left + right).bindings == (a, b)
    assert (right + left).bindings == (b, a)
    assert (left + left).bindings == (a,)
    assert left.bindings == (a,) and right.bindings == (b,)


def test_modules_are_equal_iff_they_hold_the_same_bindings_in_the_same_order() -> None:
    a, b = make("a"), make("b")
    assert Module((a, b)) == Module((a, b))
    assert Module((a, b)) != Module((b, a))
    assert Module((a,)) != Module((make("a"),))
    assert hash(Module((a, b))) == hash(Module((a, b)))


def test_a_module_is_immutable() -> None:
    module = Module((make("a"),))
    with pytest.raises(dataclasses.FrozenInstanceError):
        untyped(module).bindings = ()
    assert isinstance(module.bindings, tuple)
    assert isinstance(Module(untyped([make("a")])).bindings, tuple)


def test_a_module_def_is_frozen_where_a_module_is_expected() -> None:
    definition = ModuleDef()
    definition.make(int).named("a").using().value(1)
    base = Module((make("b"),))
    assert names(Module.of(base, definition)) == "ba"
    assert names(base + definition) == "ba"
    assert names(base.overridden_by(definition)) == "ba"
    snapshot = as_module(definition)
    definition.make(int).named("c").using().value(3)
    assert names(snapshot) == "a"
    assert as_module(base) is base


def test_what_is_neither_a_module_nor_a_builder_is_refused() -> None:
    with pytest.raises(
        DefinitionError, match="is neither a Module nor a ModuleDef: pass an instance"
    ):
        Module.of(untyped(ModuleDef))
    with pytest.raises(DefinitionError, match="42 is neither a Module nor a ModuleDef"):
        Module.empty() + untyped(42)
    with pytest.raises(DefinitionError, match="None is neither a Module nor a ModuleDef"):
        Module.empty().overridden_by(untyped(None))


def test_a_module_is_rendered_one_binding_per_line() -> None:
    module = Module((make("a", line=1), make("b", Repo.Prod, line=2)))
    assert str(module) == (
        "make int@a := value (app/definitions.py:1)\n"
        "make int@b {repo:prod} := value (app/definitions.py:2)"
    )
    assert str(Module.empty()) == ""


# ---- overriding ----


def override_fixture() -> tuple[Module, Module]:
    base = Module(
        (
            make("k", Repo.Prod),
            make("k", Repo.Dummy),
            make("other"),
            binding(BindingKind.MODIFY, "k"),
            binding(BindingKind.SET, "s"),
            binding(BindingKind.ELEMENT, "s"),
        )
    )
    over = Module(
        (
            make("k"),
            binding(BindingKind.MODIFY, "k"),
            binding(BindingKind.SET, "s"),
            binding(BindingKind.ELEMENT, "s"),
        )
    )
    return base, over


def test_overridden_by_replaces_by_key_and_accumulates_elements_and_modifications() -> None:
    base, over = override_fixture()
    result = base.overridden_by(over)
    lines = [
        f"{b.kind} {b.key.name}" + ("".join(f" {tag}" for tag in b.tags)) for b in result.bindings
    ]
    # every tagged variant of k is replaced; the modifications and the elements of both stay, in
    # order; the declaration of the set is replaced by the overriding one
    assert lines == [
        "make other",
        "modify k",
        "element s",
        "make k",
        "modify k",
        "set s",
        "element s",
    ]
    assert result.bindings[3:] == over.bindings


def test_overriding_twice_by_the_same_module_changes_nothing() -> None:
    base, over = override_fixture()
    result = base.overridden_by(over)
    assert same_bindings(result.overridden_by(over), result)


def test_the_empty_module_is_neutral_for_overriding() -> None:
    base, _ = override_fixture()
    assert same_bindings(base.overridden_by(Module.empty()), base)
    assert same_bindings(Module.empty().overridden_by(base), base)


def test_a_binding_that_both_modules_have_stays_where_it_is() -> None:
    shared, other = make("k"), make("other")
    base = Module((shared, other))
    over = Module((shared, make("k", Repo.Prod)))
    assert base.overridden_by(over).bindings == (shared, other, over.bindings[1])


def test_overriding_does_not_change_its_operands() -> None:
    base, over = override_fixture()
    before = (base.bindings, over.bindings)
    base.overridden_by(over)
    assert (base.bindings, over.bindings) == before


def test_a_single_component_that_overrides_a_set_leaves_the_elements_behind_which_is_refused() -> (
    None
):
    base, _ = override_fixture()
    single = Module((make("s", line=40),))
    with pytest.raises(DefinitionError) as raised:
        base.overridden_by(single)
    assert raised.value.problems == (
        "app/definitions.py:40: binding of int@s: the key is bound as a single component here "
        "and as a set at app/definitions.py:1",
    )


# ---- validity ----


def test_a_module_reports_every_contradiction_of_kinds_in_one_error() -> None:
    plugins = "list[Plugin]"
    single = binding(BindingKind.MAKE, plugins, line=10)
    declaration = binding(BindingKind.SET, plugins, line=20)
    element = binding(BindingKind.ELEMENT, plugins, line=21)
    modification = binding(BindingKind.MODIFY, plugins, line=30)
    lone_element = binding(BindingKind.ELEMENT, "orphans", line=50)
    lone_single = binding(BindingKind.MAKE, "orphans", line=51)
    two_choices = make("tagged", Repo.Prod, Repo.Dummy, line=60)
    with pytest.raises(DefinitionError) as raised:
        Module(
            (
                declaration,
                element,
                single,
                modification,
                declaration,
                lone_element,
                lone_single,
                two_choices,
            )
        )
    error = raised.value
    assert error.origin is None and error.key is None
    assert error.problems == (
        'app/definitions.py:60: binding of int@tagged: two choices of the axis "repo": '
        '"dummy" and "prod"',
        f"app/definitions.py:10: binding of int@{plugins}: the key is bound as a single "
        "component here and as a set at app/definitions.py:20",
        f"app/definitions.py:30: binding of int@{plugins}: a set cannot be modified (the set "
        "is declared at app/definitions.py:20): add an element instead",
        "app/definitions.py:51: binding of int@orphans: the key is bound as a single component "
        "here and as a set at app/definitions.py:50",
    )
    assert str(error).startswith("4 problems\n    ")


def test_a_modification_of_another_key_and_tagged_variants_are_valid() -> None:
    Module(
        (
            binding(BindingKind.SET, "s"),
            binding(BindingKind.MODIFY, "single"),
            make("single", Repo.Prod),
            make("single", Repo.Dummy),
            make("single", Repo.Prod, Mode.Test),
            make("single"),
            make("single"),
        )
    )


def test_composition_is_validated_too() -> None:
    single = Module((make("k"),))
    declared = Module((binding(BindingKind.SET, "k"),))
    for compose in (lambda: Module.of(single, declared), lambda: single + declared):
        with pytest.raises(DefinitionError, match="bound as a single component here and as a set"):
            compose()


# ---- what a module tells about itself ----


def test_keys_lists_what_is_made_or_declared_as_a_set_once_and_in_order() -> None:
    module = Module(
        (
            binding(BindingKind.MODIFY, "modified-only"),
            make("b", Repo.Prod),
            binding(BindingKind.ELEMENT, "elements-only"),
            binding(BindingKind.SET, "s"),
            make("a"),
            make("b", Repo.Dummy),
            binding(BindingKind.ELEMENT, "s"),
        )
    )
    assert module.keys() == (key("b"), key("s"), key("a"))
    assert Module.empty().keys() == ()


def test_axes_lists_the_axes_of_the_module_and_of_its_subcontexts_in_order() -> None:
    class Scene(Axis):
        Managed = 1
        Provided = 2

    inner = Module((make("in", Scene.Managed),))
    module = Module(
        (
            make("a", World.Mock),
            binding(BindingKind.MAKE, "sub", implementation=SubcontextImpl(inner, (), key("in"))),
            make("b", Repo.Dummy, World.Real),
            make("c", Mode.Test, Repo.Prod),
        )
    )
    assert module.axes() == (World, Scene, Repo, Mode)
    assert Module.empty().axes() == ()


# ---- the laws of composition, on random modules ----


def test_composition_follows_its_laws_and_never_changes_its_operands() -> None:
    rng = random.Random(11)
    axes: list[type[Axis]] = [Mode, Repo, World]

    def tags() -> list[Axis]:
        return [rng.choice(list(axis)) for axis in axes if rng.randrange(3) == 0]

    def definition() -> Binding:
        name = f"k{rng.randrange(6)}"
        match rng.randrange(5):
            case 0 | 1:
                return make(name, *tags())
            case 2:
                return binding(BindingKind.MODIFY, name, *tags())
            case 3:
                return binding(BindingKind.SET, name + "s")
            case _:
                return binding(BindingKind.ELEMENT, name + "s", *tags())

    pool: list[tuple[Module, tuple[Binding, ...], str]] = []

    def remember(module: Module) -> None:
        if len(module.bindings) <= 150:
            pool.append((module, module.bindings, str(module)))

    def pick() -> Module:
        return rng.choice(pool)[0]

    def replaceable(b: Binding) -> bool:
        return b.kind in (BindingKind.MAKE, BindingKind.SET)

    remember(Module.empty())
    for step in range(800):
        match rng.randrange(4):
            case 0:
                remember(Module(tuple(definition() for _ in range(rng.randrange(1, 5)))))
            case 1 | 2:
                a, b, c = pick(), pick(), pick()
                union = a + b
                assert set(union.bindings) == set(a.bindings) | set(b.bindings), step
                assert union.bindings[: len(a.bindings)] == a.bindings, step
                assert same_bindings(Module.of(union, a, b), union), step
                assert same_bindings((a + b) + c, a + (b + c)), step
                remember(union)
            case _:
                base, over = pick(), pick()
                result = base.overridden_by(over)
                replaced = {one.key for one in over.bindings if replaceable(one)}
                assert set(over.bindings) <= set(result.bindings), step
                for one in base.bindings:
                    dropped = replaceable(one) and one.key in replaced and one not in over.bindings
                    assert (one in result.bindings) != dropped, step
                assert len(result.bindings) <= len(base.bindings) + len(over.bindings), step
                assert same_bindings(result.overridden_by(over), result), step
                remember(result)
        for module, bindings, text in pool:
            assert module.bindings is bindings and (step % 50 or str(module) == text), step
        if len(pool) > 60:
            del pool[1:21]


# ---- corrections after the review ----


def test_a_binding_takes_snapshots_of_its_containers() -> None:
    tags: set[Axis] = {Repo.Prod}
    annotations = ["x"]
    one = Binding(
        key("a"),
        BindingKind.MAKE,
        untyped(tags),
        ValueImpl(1),
        Origin(FILE, 1),
        untyped(annotations),
    )
    tags.add(Mode.Test)
    annotations.append("y")
    assert one.tags == frozenset({Repo.Prod}) and isinstance(one.tags, frozenset)
    assert one.annotations == ("x",) and isinstance(one.annotations, tuple)
    hash(one.tags)


def test_a_subcontext_implementation_takes_a_snapshot_of_its_local_keys() -> None:
    local_keys = [key("l")]
    implementation = SubcontextImpl(Module.empty(), untyped(local_keys), key("r"))
    local_keys.append(key("m"))
    assert implementation.local_keys == (key("l"),)
    assert isinstance(implementation.local_keys, tuple)


def test_a_weak_reference_outside_an_element_of_a_set_is_refused() -> None:
    weak = RefImpl(key("target"), True)
    for kind in (BindingKind.MAKE, BindingKind.MODIFY):
        with pytest.raises(DefinitionError) as raised:
            Module((binding(kind, "a", line=9, implementation=weak),))
        assert raised.value.problems == (
            "app/definitions.py:9: binding of int@a: a weak reference is only an element of a set",
        )
    Module((binding(BindingKind.SET, "s"), binding(BindingKind.ELEMENT, "s", implementation=weak)))


class BrokenBuilder:
    def freeze(self) -> object:
        return "nope"


def test_a_builder_whose_freeze_gives_no_module_is_refused_at_the_call() -> None:
    broken = untyped(BrokenBuilder())
    calls = [
        lambda: Module.of(broken),
        lambda: Module.empty() + broken,
        lambda: Module.empty().overridden_by(broken),
        lambda: ModuleDef().include(broken),
        lambda: ModuleDef().make_subcontext(int).with_submodule(broken),
    ]
    for call in calls:
        with pytest.raises(DefinitionError) as raised:
            call()
        assert "freeze() of " in raised.value.problems[0]
        assert "returned 'nope', which is not a Module" in raised.value.problems[0]
        assert raised.value.origin is not None and raised.value.origin.file == __file__


def test_a_forged_kind_or_implementation_fails_at_once() -> None:
    forged_implementation = Binding(
        key("a"), BindingKind.MAKE, frozenset(), untyped("forged"), Origin(FILE, 1), ()
    )
    with pytest.raises(AssertionError):
        str(forged_implementation)
    forged_kind = Binding(key("a"), untyped("make"), frozenset(), ValueImpl(1), Origin(FILE, 1), ())
    with pytest.raises(AssertionError):
        Module((forged_kind,))
