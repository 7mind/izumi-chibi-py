"""The DSL: every method, the allowed orders, every refused call, and what `freeze` reports."""

import inspect
import itertools
from collections.abc import Callable, Iterator
from typing import Annotated

import pytest

from izumi.distage import (
    Binding,
    BindingKind,
    DefinitionError,
    DIKey,
    Factory,
    Functoid,
    Id,
    Lifecycle,
    Module,
    ModuleDef,
    Origin,
    StandardAxis,
    Subcontext,
)
from izumi.distage.bindings import (
    FactoryImpl,
    FunctoidImpl,
    RefImpl,
    ResourceImpl,
    SubcontextImpl,
    ValueImpl,
)
from izumi.distage.dsl import MakeDSL
from izumi.distage.keys import key_of
from tests.definition.support import as_type, here, this_file, untyped

Mode = StandardAxis.Mode
Repo = StandardAxis.Repo
World = StandardAxis.World

HERE = this_file(__file__)


class Database:
    pass


class Postgres(Database):
    def __init__(self, url: Annotated[str, Id("url")]) -> None:
        self.url = url


class Plugin:
    pass


class AuditPlugin(Plugin):
    def __init__(self, database: Database) -> None:
        self.database = database


class Session:
    def __init__(self, database: Database, user: str) -> None:
        self.database = database
        self.user = user


def new_plugin(database: Database) -> Plugin:
    return AuditPlugin(database)


DATABASE: DIKey[object] = DIKey.of(Database)
POSTGRES: DIKey[object] = DIKey.of(Postgres)
PLUGINS: DIKey[object] = key_of(set[Plugin])


def only(module: ModuleDef) -> Binding:
    (binding,) = module.freeze().bindings
    return binding


def refused(call: Callable[..., object], *arguments: object) -> DefinitionError:
    """Run a call that the DSL must refuse, and check that the error points into the call."""
    with pytest.raises(DefinitionError) as raised:
        call(*arguments)
    error = raised.value
    lines = [line for _, _, line in call.__code__.co_lines() if line is not None]
    assert error.origin is not None
    assert error.origin.file == __file__
    assert min(lines) <= error.origin.line <= max(lines), error
    return error


def functoid_of(binding: Binding) -> Functoid[object]:
    assert isinstance(binding.implementation, FunctoidImpl | FactoryImpl)
    return binding.implementation.functoid


# ---- make ----


def test_make_binds_a_key_to_a_value() -> None:
    module = ModuleDef()
    instance = Database()
    line = here(1)
    module.make(Database).using().value(instance)
    binding = only(module)
    assert binding.key == DATABASE
    assert binding.kind is BindingKind.MAKE
    assert binding.tags == frozenset() and binding.annotations == ()
    assert binding.implementation == ValueImpl(instance)
    assert binding.origin == Origin(__file__, line)


def test_using_type_binds_the_constructor_of_a_class() -> None:
    module = ModuleDef()
    module.make(Database).using().type(Postgres)
    functoid = functoid_of(only(module))
    assert functoid.dependencies() == (key_of(str, "url"),)
    assert isinstance(functoid.call({"url": "pg"}), Postgres)


def test_using_func_binds_a_function_and_an_async_function() -> None:
    async def connect(url: Annotated[str, Id("url")]) -> Database:
        return Postgres(url)

    module = ModuleDef()
    module.make(Plugin).using().func(new_plugin)
    module.make(Database).using().func(connect)
    plugin, database = module.freeze().bindings
    assert functoid_of(plugin).dependencies() == (DATABASE,)
    assert not functoid_of(plugin).is_async
    assert functoid_of(database).is_async


def test_using_functoid_binds_a_functoid_as_it_is() -> None:
    functoid = Functoid.of(Postgres).annotate_arg("url", "replica")
    module = ModuleDef()
    module.make(Database).using().functoid(functoid)
    assert only(module).implementation == FunctoidImpl(functoid)


def test_using_from_resource_binds_a_lifecycle() -> None:
    lifecycle = Lifecycle.from_factory(Postgres)
    module = ModuleDef()
    module.make(Database).using().from_resource(lifecycle)
    assert only(module).implementation == ResourceImpl(lifecycle)


def test_using_ref_binds_the_component_of_another_key() -> None:
    module = ModuleDef()
    module.make(Database).using().ref(Postgres)
    module.make(Database).named("replica").using().ref(Postgres, "replica")
    module.make(Database).named("other").using().ref(DIKey.of(Postgres, "third"))
    targets = [binding.implementation for binding in module.freeze().bindings]
    assert targets == [
        RefImpl(POSTGRES, False),
        RefImpl(DIKey.of(Postgres, "replica"), False),
        RefImpl(DIKey.of(Postgres, "third"), False),
    ]


def test_named_tagged_and_annotated_shape_the_binding() -> None:
    module = ModuleDef()
    module.make(Database).named("main").tagged(Repo.Prod).tagged(Mode.Test, Repo.Prod).annotated(
        "role", 1
    ).annotated(2).using().type(Postgres)
    binding = only(module)
    assert binding.key == DIKey.of(Database, "main")
    assert binding.tags == frozenset({Repo.Prod, Mode.Test})
    assert binding.annotations == ("role", 1, 2)


def test_make_of_an_annotated_type_is_the_named_key() -> None:
    module = ModuleDef()
    module.make(as_type(Annotated[Database, Id("replica")])).using().type(Postgres)
    assert only(module).key == DIKey.of(Database, "replica")


def test_the_steps_before_using_may_come_in_any_order() -> None:
    steps: dict[str, Callable[[MakeDSL[Database]], MakeDSL[Database]]] = {
        "named": lambda dsl: dsl.named("main"),
        "tagged": lambda dsl: dsl.tagged(Repo.Prod),
        "aliased": lambda dsl: dsl.aliased(Postgres),
        "annotated": lambda dsl: dsl.annotated("x"),
    }
    for order in itertools.permutations(steps):
        module = ModuleDef()
        dsl = module.make(Database)
        for step in order:
            dsl = steps[step](dsl)
        dsl.using().value(Postgres("pg"))
        main, alias = module.freeze().bindings
        assert (main.key, main.tags, main.annotations) == (
            DIKey.of(Database, "main"),
            frozenset({Repo.Prod}),
            ("x",),
        ), order
        assert alias.key == POSTGRES and alias.tags == frozenset({Repo.Prod}), order
        assert alias.implementation == RefImpl(DIKey.of(Database, "main"), False), order


# ---- aliases ----


def test_an_alias_is_a_second_binding_that_refers_to_the_first() -> None:
    module = ModuleDef()
    line = here(1)
    (
        module.make(Postgres)
        .annotated("main")
        .aliased(Database)
        .tagged(Repo.Prod)
        .aliased(Database, "second")
        .aliased(DIKey.of(Database, "third"))
        .using()
        .value(Postgres("pg"))
    )
    main, first, second, third = module.freeze().bindings
    assert main.key == POSTGRES and main.origin.line == line + 1
    assert main.annotations == ("main",)
    expected = [
        (first, DATABASE, 3),
        (second, DIKey.of(Database, "second"), 5),
        (third, DIKey.of(Database, "third"), 6),
    ]
    for alias, key, offset in expected:
        assert alias.key == key
        assert alias.kind is BindingKind.MAKE
        assert alias.implementation == RefImpl(POSTGRES, False)
        # tagged after the first alias: it is conditional all the same
        assert alias.tags == frozenset({Repo.Prod})
        assert alias.annotations == ()
        assert alias.origin == Origin(__file__, line + offset)


def test_wrong_aliases_are_refused_where_they_are_made() -> None:
    module = ModuleDef()
    error = refused(lambda: module.make(Database).aliased(Database))
    assert error.problems == ("an alias must differ from the key it is an alias of",)
    assert error.key == DATABASE
    error = refused(lambda: module.make(Database).aliased(Database, "x").named("x"))
    assert error.problems == ("an alias must differ from the key it is an alias of",)
    error = refused(lambda: module.make(Postgres).aliased(Database).aliased(Database))
    assert error.problems == ("the alias Database is given twice",)
    error = refused(lambda: module.make(Postgres).aliased(DIKey.of(Database), "x"))
    assert error.problems == (
        "the key Database is given together with the name 'x': name the key itself",
    )
    error = refused(lambda: module.make(Postgres).aliased(untyped(None)))
    assert error.problems == ("None is not a key: no component has the type None",)
    assert error.key == POSTGRES


def test_a_refused_alias_leaves_the_definition_as_it_was() -> None:
    module = ModuleDef()
    dsl = module.make(Postgres).aliased(Database)
    refused(lambda: dsl.aliased(Database))
    dsl.using().value(Postgres("pg"))
    assert [binding.key for binding in module.freeze().bindings] == [POSTGRES, DATABASE]


def test_a_refused_name_leaves_the_key_as_it_was() -> None:
    module = ModuleDef()
    dsl = module.make(Database).aliased(Database, "x")
    refused(lambda: dsl.named("x"))
    dsl.using().value(Database())
    assert [binding.key for binding in module.freeze().bindings] == [
        DATABASE,
        DIKey.of(Database, "x"),
    ]


# ---- refused calls of make ----


def test_a_refused_call_names_the_binding_and_the_line_of_the_caller() -> None:
    module = ModuleDef()
    with pytest.raises(DefinitionError) as raised:
        line = here(1)
        module.make(Database).named("")
    error = raised.value
    assert error.origin == Origin(__file__, line)
    assert error.key == DATABASE
    assert (
        str(error)
        == f"{HERE}:{line}: binding of Database: the name of the key of Database is empty"
    )


def test_a_key_is_named_once() -> None:
    module = ModuleDef()
    error = refused(lambda: module.make(Database).named("a").named("b"))
    assert error.problems == ("the key has the name 'a' already and cannot be named 'b'",)
    assert error.key == DIKey.of(Database, "a")
    form = as_type(Annotated[Database, Id("a")])
    starts: list[Callable[..., object]] = [
        module.make,
        module.many,
        module.modify,
        module.make_subcontext,
    ]
    for start in starts:
        error = refused(lambda start: start(form).named("b"), start)
        assert error.problems == ("the key has the name 'a' already and cannot be named 'b'",)


def test_what_is_not_a_key_is_refused_by_every_start() -> None:
    module = ModuleDef()
    starts: list[Callable[..., object]] = [
        module.make,
        module.many,
        module.modify,
        module.make_subcontext,
    ]
    for start in starts:
        error = refused(lambda start: start(None), start)
        assert error.problems == ("None is not a key: no component has the type None",)
        error = refused(lambda start: start(int | None), start)
        assert "the union int | None is not a key" in error.problems[0]


def test_tagged_accepts_only_choices_and_one_choice_per_axis() -> None:
    module = ModuleDef()
    error = refused(lambda: module.make(Database).tagged(untyped("prod")))
    assert error.problems == ("'prod' is not a choice: a choice is a member of an axis",)
    error = refused(lambda: module.make(Database).tagged(untyped(Repo)))
    assert error.problems == ("<enum 'Repo'> is not a choice: a choice is a member of an axis",)
    error = refused(lambda: module.make(Database).tagged(Repo.Prod, Repo.Dummy))
    assert error.problems == ('two choices of the axis "repo": "prod" and "dummy"',)


def test_a_second_choice_of_an_axis_is_refused_at_the_call_that_adds_it() -> None:
    module = ModuleDef()
    dsl = module.make(Database).tagged(Repo.Prod, Mode.Test)
    error = refused(lambda: dsl.tagged(Repo.Dummy))
    assert error.problems == ('two choices of the axis "repo": "prod" and "dummy"',)
    assert error.key == DATABASE
    dsl.tagged(Repo.Prod).using().type(Postgres)
    assert only(module).tags == frozenset({Repo.Prod, Mode.Test})


def test_a_refused_call_leaves_its_definition_started() -> None:
    module = ModuleDef()
    refused(lambda: module.make(Database).tagged(untyped("prod")))
    with pytest.raises(DefinitionError, match="binding of Database: no implementation"):
        module.freeze()


def test_after_using_only_the_implementation_can_follow() -> None:
    module = ModuleDef()
    calls: dict[str, Callable[[MakeDSL[Database]], object]] = {
        "named": lambda dsl: dsl.named("x"),
        "tagged": lambda dsl: dsl.tagged(Repo.Prod),
        "aliased": lambda dsl: dsl.aliased(Postgres),
        "annotated": lambda dsl: dsl.annotated(1),
        "using": lambda dsl: dsl.using(),
    }
    for method, call in calls.items():
        dsl = module.make(Database)
        dsl.using()
        error = refused(call, dsl)
        assert error.problems == (
            f"{method}() after using(): only the implementation can follow using()",
        )
        assert error.key == DATABASE


def test_a_finished_definition_refuses_every_further_call() -> None:
    module = ModuleDef()
    dsl = module.make(Database)
    using = dsl.using()
    using.value(Postgres("pg"))
    calls: dict[str, Callable[[], object]] = {
        "named": lambda: dsl.named("x"),
        "tagged": lambda: dsl.tagged(Repo.Prod),
        "aliased": lambda: dsl.aliased(Postgres),
        "annotated": lambda: dsl.annotated(1),
        "using": lambda: dsl.using(),
        "value": lambda: using.value(Postgres("pg")),
        "type": lambda: using.type(Postgres),
        "func": lambda: using.func(Database),
        "functoid": lambda: using.functoid(Functoid.of(Database)),
        "from_resource": lambda: using.from_resource(Lifecycle.from_factory(Database)),
        "ref": lambda: using.ref(Postgres),
        "factory_type": lambda: untyped(using).factory_type(Database),
        "factory_func": lambda: untyped(using).factory_func(Database),
    }
    for method, call in calls.items():
        error = refused(call)
        assert error.problems == (
            f"{method}() on a finished definition: it has its implementation",
        )
    assert len(module.freeze().bindings) == 1


def test_wrong_implementations_are_refused_with_the_binding_named() -> None:
    module = ModuleDef()
    error = refused(lambda: module.make(Database).using().type(untyped(new_plugin)))
    assert "is not a class: a function is bound with func()" in error.problems[0]
    error = refused(lambda: module.make(Database).using().func(lambda url: Postgres(url)))
    assert error.key == DATABASE
    assert error.problems[0].endswith(
        "<lambda>: the parameter 'url' has no annotation, "
        "so it is not known which component it receives"
    )
    error = refused(lambda: module.make(Database).using().functoid(untyped(Postgres)))
    assert "is not a Functoid: a function is bound with func()" in error.problems[0]
    error = refused(lambda: module.make(Database).using().from_resource(untyped(Postgres)))
    assert "is not a Lifecycle: make one with Lifecycle.make" in error.problems[0]
    error = refused(lambda: module.make(Database).using().ref(Database))
    assert error.problems == ("the binding refers to its own key",)
    error = refused(lambda: module.make(Database).using().ref(DIKey.of(Database), "x"))
    assert "is given together with the name 'x'" in error.problems[0]

    def generate() -> Iterator[Database]:
        yield Database()

    error = refused(lambda: module.make(Database).using().func(untyped(generate)))
    assert "is a generator function: it is a resource" in error.problems[0]


def test_a_refused_implementation_leaves_the_definition_open_for_another() -> None:
    module = ModuleDef()
    using = module.make(Database).using()
    refused(lambda: using.type(untyped(42)))
    using.type(Postgres)
    assert only(module).key == DATABASE


# ---- freeze ----


def test_freeze_reports_every_unfinished_definition_with_its_position() -> None:
    module = ModuleDef()
    line = here(1)
    module.make(Database)
    module.make(Database).named("started").tagged(Repo.Prod).using()
    module.make(str).using().value("finished")
    module.modify(Database).tagged(Repo.Prod)
    module.make_subcontext(Session).local_dependency(str)
    module.many(Plugin)
    with pytest.raises(DefinitionError) as raised:
        module.freeze()
    error = raised.value
    assert error.origin is None and error.key is None
    assert error.problems == (
        f"{HERE}:{line}: binding of Database: "
        "no implementation: finish the definition with a method of using()",
        f"{HERE}:{line + 1}: binding of Database@started: "
        "no implementation: finish the definition with a method of using()",
        f"{HERE}:{line + 3}: binding of Database: no function: finish the definition with by()",
        f"{HERE}:{line + 4}: binding of Subcontext[Session]: "
        "no module: give it with with_submodule()",
    )


def test_freezing_twice_gives_the_same_binding_objects() -> None:
    module = ModuleDef()
    module.make(Postgres).aliased(Database).using().value(Postgres("pg"))
    module.many(Plugin).add_type(AuditPlugin).add_value(Plugin())
    module.modify(Database).by(lambda database: database)
    module.make_subcontext(Session).with_submodule(Module.empty())
    first, second = module.freeze(), module.freeze()
    assert len(first.bindings) == 7
    assert all(a is b for a, b in zip(first.bindings, second.bindings, strict=True))
    assert first == second


def test_a_later_definition_does_not_change_the_bindings_of_earlier_ones() -> None:
    module = ModuleDef()
    plugins = module.many(Plugin).add_value(Plugin())
    module.make(str).using().value("x")
    first = module.freeze()
    plugins.add_value(Plugin())
    module.make(int).using().value(1)
    second = module.freeze()
    assert len(first.bindings) == 3 and len(second.bindings) == 5
    declaration, element, added, text, number = second.bindings
    assert (declaration, element, text) == first.bindings
    assert added.kind is BindingKind.ELEMENT and number.key == key_of(int)


def test_definitions_are_registered_in_the_order_they_are_started() -> None:
    module = ModuleDef()
    first = module.make(str).named("first")
    second = module.make(str).named("second")
    second.using().value("2")
    first.using().value("1")
    assert [binding.key.name for binding in module.freeze().bindings] == ["first", "second"]


def test_an_empty_module_def_freezes_to_the_empty_module() -> None:
    assert ModuleDef().freeze() == Module.empty()


def test_a_subclass_defines_its_bindings_in_its_constructor() -> None:
    class AppModule(ModuleDef):
        def __init__(self, url: str) -> None:
            super().__init__()
            self.make(str).named("url").using().value(url)
            self.make(Database).tagged(Repo.Prod).using().type(Postgres)

    module = AppModule("pg").freeze()
    assert module.keys() == (key_of(str, "url"), DATABASE)
    assert all(binding.origin.file == __file__ for binding in module.bindings)
    # every instance is a definition of its own
    assert AppModule("pg").freeze() != AppModule("pg").freeze()


def test_bindings_that_cannot_be_in_one_module_are_refused_by_freeze() -> None:
    module = ModuleDef()
    module.make(as_type(set[Plugin])).using().value(set())
    module.many(Plugin)
    with pytest.raises(DefinitionError, match="bound as a single component here and as a set"):
        module.freeze()


# ---- include ----


def test_include_adds_the_bindings_of_another_module_at_its_position() -> None:
    included = ModuleDef()
    included.make(str).named("included").using().value("i")
    other = ModuleDef()
    other.make(str).named("other").using().value("o")

    module = ModuleDef()
    module.make(str).named("before").using().value("b")
    module.include(included)
    module.include(other.freeze())
    module.make(str).named("after").using().value("a")
    assert [binding.key.name for binding in module.freeze().bindings] == [
        "before",
        "included",
        "other",
        "after",
    ]
    assert module.freeze().bindings[1] is included.freeze().bindings[0]


def test_include_freezes_a_module_def_at_the_call() -> None:
    included = ModuleDef()
    included.make(str).named("early").using().value("e")
    module = ModuleDef()
    module.include(included)
    included.make(str).named("late").using().value("l")
    assert [binding.key.name for binding in module.freeze().bindings] == ["early"]

    unfinished = ModuleDef()
    unfinished.make(str)
    with pytest.raises(DefinitionError, match="no implementation"):
        module.include(unfinished)


def test_a_definition_included_twice_is_one_binding() -> None:
    shared = ModuleDef()
    shared.make(str).using().value("s")
    left, right = ModuleDef(), ModuleDef()
    left.include(shared)
    right.include(shared)
    module = ModuleDef()
    module.include(left)
    module.include(right)
    module.include(shared)
    assert len(module.freeze().bindings) == 1


def test_include_refuses_what_is_not_a_module() -> None:
    error = refused(lambda: ModuleDef().include(untyped(ModuleDef)))
    assert "is neither a Module nor a ModuleDef: pass an instance" in error.problems[0]


# ---- sets ----


def test_many_alone_declares_an_empty_set() -> None:
    module = ModuleDef()
    line = here(1)
    module.many(Plugin)
    binding = only(module)
    assert binding.key == PLUGINS and str(binding.key) == "set[Plugin]"
    assert binding.kind is BindingKind.SET
    assert binding.implementation is None and binding.tags == frozenset()
    assert binding.origin == Origin(__file__, line)


def test_every_element_is_a_binding_of_the_key_of_the_set_with_its_own_position() -> None:
    instance = Plugin()
    functoid = Functoid.of(new_plugin)
    module = ModuleDef()
    line = here(1)
    (
        module.many(Plugin)
        .add_value(instance)
        .add_type(AuditPlugin)
        .add_func(new_plugin)
        .add_functoid(functoid)
        .ref(AuditPlugin)
        .ref(Plugin, "named")
        .weak(AuditPlugin)
        .weak(DIKey.of(Plugin, "weak"))
    )
    declaration, *elements = module.freeze().bindings
    assert declaration.kind is BindingKind.SET and declaration.origin.line == line + 1
    assert [element.origin.line for element in elements] == [line + 2 + i for i in range(8)]
    for element in elements:
        assert element.key == PLUGINS
        assert element.kind is BindingKind.ELEMENT
        assert element.tags == frozenset() and element.annotations == ()
    value, by_type, by_func, by_functoid, ref, named_ref, weak, named_weak = elements
    assert value.implementation == ValueImpl(instance)
    assert functoid_of(by_type).name.endswith("AuditPlugin")
    assert functoid_of(by_type).dependencies() == (DATABASE,)
    assert functoid_of(by_func).name.endswith("new_plugin")
    assert by_functoid.implementation == FunctoidImpl(functoid)
    assert ref.implementation == RefImpl(key_of(AuditPlugin), False)
    assert named_ref.implementation == RefImpl(key_of(Plugin, "named"), False)
    assert weak.implementation == RefImpl(key_of(AuditPlugin), True)
    assert named_weak.implementation == RefImpl(key_of(Plugin, "weak"), True)
    # the elements are not keys of the module themselves
    assert module.freeze().keys() == (PLUGINS,)


def test_a_set_is_named_before_its_first_element() -> None:
    module = ModuleDef()
    module.many(Plugin).named("main").add_value(Plugin())
    module.many(as_type(Annotated[Plugin, Id("other")])).add_value(Plugin())
    main, element, other, other_element = module.freeze().bindings
    assert main.key == element.key == key_of(set[Plugin], "main")
    assert other.key == other_element.key == key_of(set[Plugin], "other")

    error = refused(lambda: module.many(Plugin).add_value(Plugin()).named("late"))
    assert error.problems == ("named() after an element: name the set before its elements",)
    assert error.key == PLUGINS
    error = refused(lambda: module.many(Plugin).named("a").named("b"))
    assert error.problems == ("the key has the name 'a' already and cannot be named 'b'",)


def test_tagged_makes_the_element_added_last_conditional() -> None:
    module = ModuleDef()
    (
        module.many(Plugin)
        .add_type(AuditPlugin)
        .tagged(Repo.Prod)
        .add_value(Plugin())
        .ref(AuditPlugin)
        .tagged(World.Mock)
        .tagged(Mode.Test, World.Mock)
    )
    declaration, first, second, third = module.freeze().bindings
    assert declaration.tags == frozenset()
    assert first.tags == frozenset({Repo.Prod})
    assert second.tags == frozenset()
    assert third.tags == frozenset({World.Mock, Mode.Test})


def test_tagged_on_a_set_is_refused_before_an_element_and_for_a_second_choice() -> None:
    module = ModuleDef()
    error = refused(lambda: module.many(Plugin).tagged(Repo.Prod))
    assert error.problems == (
        "tagged() before an element: a set has no condition, its elements have",
    )
    error = refused(lambda: module.many(Plugin).add_value(Plugin()).tagged(Repo.Prod, Repo.Dummy))
    assert error.problems == ('two choices of the axis "repo": "prod" and "dummy"',)
    error = refused(lambda: module.many(Plugin).add_value(Plugin()).tagged(untyped("x")))
    assert error.problems == ("'x' is not a choice: a choice is a member of an axis",)
    # the next element starts without a condition
    module.many(Plugin).named("ok").add_value(Plugin()).tagged(Repo.Prod).add_value(
        Plugin()
    ).tagged(Repo.Dummy)


def test_tagging_an_element_after_a_freeze_replaces_only_that_binding() -> None:
    module = ModuleDef()
    plugins = module.many(Plugin).add_value(Plugin()).add_value(Plugin())
    declaration, first, second = module.freeze().bindings
    plugins.tagged(Repo.Prod)
    declaration_after, first_after, second_after = module.freeze().bindings
    assert declaration_after is declaration and first_after is first
    assert second_after is not second
    assert second.tags == frozenset() and second_after.tags == frozenset({Repo.Prod})


def test_wrong_elements_are_refused() -> None:
    module = ModuleDef()
    error = refused(lambda: module.many(Plugin).add_type(untyped(new_plugin)))
    assert "is not a class" in error.problems[0] and error.key == PLUGINS
    error = refused(lambda: module.many(Plugin).add_func(lambda database: AuditPlugin(database)))
    assert "<lambda>: the parameter 'database' has no annotation" in error.problems[0]
    error = refused(lambda: module.many(Plugin).add_functoid(untyped(new_plugin)))
    assert "is not a Functoid" in error.problems[0]
    error = refused(lambda: module.many(Plugin).ref(untyped(None)))
    assert error.problems == ("None is not a key: no component has the type None",)
    error = refused(lambda: module.many(Plugin).weak(DIKey.of(Plugin), "x"))
    assert "is given together with the name 'x'" in error.problems[0]
    # nothing was added by a refused call
    module.many(Plugin).named("checked")
    assert all(binding.kind is BindingKind.SET for binding in module.freeze().bindings)


def test_the_elements_of_two_modules_are_all_in_the_module_of_both() -> None:
    first, second = ModuleDef(), ModuleDef()
    first.many(Plugin).add_value(Plugin()).add_value(Plugin())
    second.many(Plugin).add_value(Plugin())
    both = Module.of(first, second)
    kinds = [binding.kind for binding in both.bindings]
    assert kinds.count(BindingKind.SET) == 2 and kinds.count(BindingKind.ELEMENT) == 3
    assert both.keys() == (PLUGINS,)


# ---- modify ----


def test_modify_binds_a_function_whose_first_parameter_is_the_component() -> None:
    def rename(database, url: Annotated[str, Id("url")]):
        return (database, url)

    module = ModuleDef()
    line = here(1)
    module.modify(Database).named("main").tagged(Repo.Prod).by(rename)
    binding = only(module)
    assert binding.key == DIKey.of(Database, "main")
    assert binding.kind is BindingKind.MODIFY
    assert binding.tags == frozenset({Repo.Prod})
    assert binding.origin == Origin(__file__, line)
    functoid = functoid_of(binding)
    assert [(p.name, p.key) for p in functoid.params] == [
        ("database", DIKey.of(Database, "main")),
        ("url", key_of(str, "url")),
    ]
    database = Database()
    assert functoid.call({"database": database, "url": "pg"}) == (database, "pg")


def test_modify_takes_a_lambda_an_async_function_and_a_functoid() -> None:
    async def wrap(database: Database) -> Database:
        return database

    functoid = Functoid.of(new_plugin)
    module = ModuleDef()
    module.modify(Database).by(lambda database: database)
    module.modify(Database).by(wrap)
    module.modify(Plugin).by(functoid)
    by_lambda, by_async, by_functoid = module.freeze().bindings
    assert functoid_of(by_lambda).params[0].key == DATABASE
    assert functoid_of(by_async).is_async
    assert by_functoid.implementation == FunctoidImpl(functoid)


def test_wrong_modifications_are_refused() -> None:
    module = ModuleDef()
    error = refused(lambda: module.modify(Database).by(lambda: Database()))
    assert error.problems[0].endswith("has no parameter to receive the Database it modifies")
    assert error.key == DATABASE
    error = refused(lambda: module.modify(Database).by(Functoid.pure(Database())))
    assert error.problems == ("value has no parameter to receive the Database it modifies",)
    added = Functoid.pure(Database()).add_dependency(key_of(str))
    error = refused(lambda: module.modify(Database).by(added))
    assert error.problems == ("value has no parameter to receive the Database it modifies",)
    error = refused(
        lambda: module.modify(Database).by(untyped(lambda database, other: (database, other)))
    )
    assert "<lambda>: the parameter 'other' has no annotation" in error.problems[0]
    error = refused(lambda: module.modify(Database).tagged(Repo.Prod).tagged(Repo.Dummy))
    assert error.problems == ('two choices of the axis "repo": "prod" and "dummy"',)
    error = refused(lambda: module.modify(Database).named("a").named("b"))
    assert error.problems == ("the key has the name 'a' already and cannot be named 'b'",)


def test_a_finished_modification_refuses_every_further_call() -> None:
    module = ModuleDef()
    dsl = module.modify(Database)
    dsl.by(lambda database: database)
    calls: dict[str, Callable[[], object]] = {
        "named": lambda: dsl.named("x"),
        "tagged": lambda: dsl.tagged(Repo.Prod),
        "by": lambda: dsl.by(lambda database: database),
    }
    for method, call in calls.items():
        error = refused(call)
        assert error.problems == (f"{method}() on a finished definition: it has its function",)
    assert len(module.freeze().bindings) == 1


# ---- factories ----


def test_a_factory_is_bound_to_a_class_or_a_function() -> None:
    def open_session(database: Database, user: str) -> Session:
        return Session(database, user)

    module = ModuleDef()
    module.make(Factory[Session]).tagged(Repo.Prod).using().factory_type(Session)
    module.make(Factory[Session]).named("func").using().factory_func(open_session)
    by_type, by_func = module.freeze().bindings
    assert by_type.key == key_of(Factory[Session]) and str(by_type.key) == "Factory[Session]"
    assert by_type.kind is BindingKind.MAKE and by_type.tags == frozenset({Repo.Prod})
    for binding in (by_type, by_func):
        implementation = binding.implementation
        assert isinstance(implementation, FactoryImpl)
        assert implementation.product is Session
        # every parameter is listed: which are injected is decided when a plan is made
        assert implementation.functoid.dependencies() == (DATABASE, key_of(str))
    assert str(by_func.key) == "Factory[Session]@func"


def test_a_factory_is_refused_for_a_key_that_is_not_a_factory() -> None:
    module = ModuleDef()
    error = refused(lambda: untyped(module.make(Session).using()).factory_type(Session))
    assert error.problems == ("factory_type() binds a key Factory[X], and Session is not one",)
    error = refused(lambda: untyped(module.make(Factory).using()).factory_func(Session))
    assert error.problems == ("factory_func() binds a key Factory[X], and Factory is not one",)
    error = refused(lambda: module.make(Factory[Session]).using().factory_type(untyped(new_plugin)))
    assert "is not a class" in error.problems[0]


# ---- subcontexts ----


def test_a_subcontext_is_bound_with_its_module_and_its_local_dependencies() -> None:
    request = ModuleDef()
    request.make(Session).using().type(Session)
    module = ModuleDef()
    line = here(1)
    (
        module.make_subcontext(Session)
        .named("request")
        .tagged(Repo.Prod)
        .with_submodule(request)
        .local_dependency(str)
        .local_dependency(int, "attempt")
        .local_dependency(DIKey.of(Database, "replica"))
    )
    binding = only(module)
    assert binding.key == key_of(Subcontext[Session], "request")
    assert str(binding.key) == "Subcontext[Session]@request"
    assert binding.kind is BindingKind.MAKE
    assert binding.tags == frozenset({Repo.Prod})
    assert binding.origin == Origin(__file__, line + 1)
    implementation = binding.implementation
    assert isinstance(implementation, SubcontextImpl)
    assert implementation.module == request.freeze()
    assert implementation.local_keys == (
        key_of(str),
        key_of(int, "attempt"),
        DIKey.of(Database, "replica"),
    )
    assert implementation.result == key_of(Session)


def test_the_steps_of_a_subcontext_may_come_in_any_order() -> None:
    module = ModuleDef()
    module.make_subcontext(Session).local_dependency(str).with_submodule(Module.empty()).tagged(
        Repo.Prod
    ).named("late")
    binding = only(module)
    assert binding.key == key_of(Subcontext[Session], "late")
    assert binding.tags == frozenset({Repo.Prod})
    assert isinstance(binding.implementation, SubcontextImpl)
    assert binding.implementation.local_keys == (key_of(str),)


def test_the_module_of_a_subcontext_is_a_snapshot_taken_at_the_call() -> None:
    request = ModuleDef()
    request.make(Session).using().type(Session)
    module = ModuleDef()
    module.make_subcontext(Session).with_submodule(request)
    request.make(str).using().value("late")
    implementation = only(module).implementation
    assert isinstance(implementation, SubcontextImpl)
    assert implementation.module.keys() == (key_of(Session),)


def test_two_subcontexts_are_two_keys() -> None:
    module = ModuleDef()
    module.make_subcontext(Session).with_submodule(Module.empty())
    module.make_subcontext(Database).with_submodule(Module.empty())
    module.make_subcontext(as_type(Annotated[Session, Id("admin")])).with_submodule(Module.empty())
    keys = module.freeze().keys()
    assert keys == (
        key_of(Subcontext[Session]),
        key_of(Subcontext[Database]),
        key_of(Subcontext[Session], "admin"),
    )
    named = module.freeze().bindings[2].implementation
    # the name belongs to the subcontext: what a run produces is the unnamed component
    assert isinstance(named, SubcontextImpl) and named.result == key_of(Session)


def test_wrong_subcontexts_are_refused() -> None:
    module = ModuleDef()
    error = refused(
        lambda: module.make_subcontext(Session)
        .with_submodule(Module.empty())
        .with_submodule(Module.empty())
    )
    assert error.problems == ("with_submodule() twice: a subcontext has one module",)
    assert error.key == key_of(Subcontext[Session])
    error = refused(
        lambda: module.make_subcontext(Session).local_dependency(str).local_dependency(str)
    )
    assert error.problems == ("the local dependency str is given twice",)
    error = refused(lambda: module.make_subcontext(Session).local_dependency(untyped(None)))
    assert error.problems == ("None is not a key: no component has the type None",)
    error = refused(lambda: module.make_subcontext(Session).with_submodule(untyped(ModuleDef)))
    assert "is neither a Module nor a ModuleDef: pass an instance" in error.problems[0]
    error = refused(lambda: module.make_subcontext(Session).tagged(Repo.Prod, Repo.Dummy))
    assert error.problems == ('two choices of the axis "repo": "prod" and "dummy"',)
    error = refused(lambda: module.make_subcontext(Session).named("a").named("b"))
    assert error.problems == ("the key has the name 'a' already and cannot be named 'b'",)


def test_changing_a_subcontext_after_a_freeze_replaces_its_binding() -> None:
    module = ModuleDef()
    dsl = module.make_subcontext(Session).with_submodule(Module.empty())
    before = only(module)
    assert only(module) is before
    dsl.local_dependency(str)
    after = only(module)
    assert after is not before
    assert isinstance(after.implementation, SubcontextImpl)
    assert after.implementation.local_keys == (key_of(str),)


# ---- what the DSL does not do ----


def test_nothing_is_checked_about_the_type_of_a_component() -> None:
    module = ModuleDef()
    module.make(Database).using().value(untyped("not a database"))
    assert only(module).implementation == ValueImpl("not a database")


def test_the_dsl_objects_expose_only_their_methods() -> None:
    public = {name for name, _ in inspect.getmembers(MakeDSL) if not name.startswith("_")}
    assert public == {"named", "tagged", "aliased", "annotated", "using"}


# ---- corrections after the review ----


def test_a_name_that_is_not_a_string_is_refused_by_every_method_that_takes_one() -> None:
    module = ModuleDef()
    not_a_name = untyped(3)
    calls: list[Callable[[], object]] = [
        lambda: module.make(Database).named(not_a_name),
        lambda: module.make(Postgres).aliased(Database, not_a_name),
        lambda: module.make(Database).using().ref(Postgres, not_a_name),
        lambda: module.many(Plugin).named(not_a_name),
        lambda: module.many(Plugin).ref(AuditPlugin, not_a_name),
        lambda: module.many(Plugin).weak(AuditPlugin, not_a_name),
        lambda: module.modify(Database).named(not_a_name),
        lambda: module.make_subcontext(Session).named(not_a_name),
        lambda: module.make_subcontext(Session).local_dependency(str, not_a_name),
    ]
    for call in calls:
        error = refused(call)
        assert error.problems == ("the name of a key is a str, not 3",)
        assert error.key is not None
    error = refused(lambda: module.make(Database).named(untyped(None)))
    assert error.problems == ("the name of a key is a str, not None",)
    error = refused(lambda: Functoid.of(Postgres).annotate_arg("url", not_a_name))
    assert error.problems == ("the name of a key is a str, not 3",)
    error = refused(lambda: module.make(as_type(Annotated[Database, Id(not_a_name)])))
    assert error.problems == ("the value of an Id is a str, not 3",)
