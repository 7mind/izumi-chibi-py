"""The text and the graph of a plan, and what a plan says about itself."""

import logging
from typing import Annotated

from izumi.distage import (
    Activation,
    Factory,
    Functoid,
    Id,
    Injector,
    Lifecycle,
    ModuleDef,
    Plan,
    Subcontext,
)
from izumi.distage.bindings import (
    FactoryImpl,
    FunctoidImpl,
    RefImpl,
    ResourceImpl,
    SubcontextImpl,
    ValueImpl,
    implementation_string,
)
from tests.planner.support import Outside, Repo, World, here, key, planned

HERE = "tests.planner.test_rendering"


class Config:
    pass


class Database:
    def __init__(self, config: Config, log: logging.Logger) -> None:
        self.parts = (config, log)


class Cache:
    pass


class Plugin:
    pass


class Audit(Plugin):
    def __init__(self, database: Database) -> None:
        self.database = database


class Metrics(Plugin):
    pass


class Trace(Plugin):
    pass


class Handler:
    def __init__(self, database: Database, request: Annotated[str, Id("request")]) -> None:
        self.parts = (database, request)


class Session:
    def __init__(self, database: Database, user: str) -> None:
        self.parts = (database, user)


class Pool:
    pass


class App:
    def __init__(
        self,
        database: Database,
        plugins: set[Plugin],
        handle: Subcontext[Handler],
        sessions: Factory[Session],
        pool: Pool,
        main: Annotated[Plugin, Id("main")],
        cache: Cache | None = None,
    ) -> None:
        self.parts = (database, plugins, handle, sessions, pool, main, cache)


def tune(database: Database, config: Config) -> Database:
    return Database(config, database.parts[1])


def open_pool(database: Database) -> Pool:
    return Pool() if database else Pool()


def close_pool(pool: Pool) -> None:
    assert pool


def every_kind() -> tuple[ModuleDef, int]:
    """A module whose plan has every kind of step and of binding, and the line before it."""
    run = ModuleDef()
    module = ModuleDef()
    line = here(0)
    run.make(Handler).using().type(Handler)
    module.make(App).using().type(App)
    module.make(Database).tagged(Repo.Prod).using().type(Database)
    module.modify(Database).by(tune)
    module.make(Metrics).using().value(Metrics())
    module.many(Plugin).add_type(Audit).ref(Metrics).tagged(World.Real).weak(Trace)
    module.make_subcontext(Handler).with_submodule(run).local_dependency(str, "request")
    module.make(Factory[Session]).using().factory_type(Session)
    module.make(Pool).using().from_resource(Lifecycle.make(open_pool, close_pool))
    module.make(Plugin).named("main").using().ref(Metrics)
    return module, line


def the_plan() -> tuple[Plan, int]:
    module, line = every_kind()
    injector = Injector(Outside(Config))
    return planned(module, Activation(Repo.Prod, World.Real), App, injector=injector), line


def test_the_text_of_a_plan() -> None:
    plan, line = the_plan()
    at = "planner/test_rendering.py"
    assert str(plan) == (
        f"plan for App under the activation repo:prod, world:real\n"
        f"  import Config\n"
        f"  make Database := {HERE}.Database(Config, Logger) {{repo:prod}} ({at}:{line + 3})\n"
        f"    modify by {HERE}.tune(Database, Config) ({at}:{line + 4})\n"
        f"  make Metrics := value ({at}:{line + 5})\n"
        f"  set set[Plugin]\n"
        f"    + {HERE}.Audit(Database) ({at}:{line + 6})\n"
        f"    + ref Metrics {{world:real}} ({at}:{line + 6})\n"
        f"  make Subcontext[Handler] := subcontext of Handler (local: str@request) "
        f"({at}:{line + 7})\n"
        f"    each run, for Handler:\n"
        f"      import Database\n"
        f"      local str@request\n"
        f"      make Handler := {HERE}.Handler(Database, str@request) ({at}:{line + 1})\n"
        f"  make Factory[Session] := factory {HERE}.Session(Database, str) ({at}:{line + 8})\n"
        f"  make Pool := resource {HERE}.open_pool(Database) ({at}:{line + 9})\n"
        f"  make Plugin@main := ref Metrics ({at}:{line + 10})\n"
        f"  make App := {HERE}.App(Database, set[Plugin], Subcontext[Handler], "
        f"Factory[Session], Pool, Plugin@main, Cache?) ({at}:{line + 2})"
    )


def test_the_graph_of_a_plan() -> None:
    plan, _ = the_plan()
    assert plan.to_dot() == (
        "digraph plan {\n"
        "  rankdir=LR;\n"
        '  node [shape=box, fontname="monospace"];\n'
        '  n0 [label="Config\\n(imported)", style=dashed];\n'
        f'  n1 [label="Database\\n{HERE}.Database\\n{{repo:prod}}"];\n'
        '  n2 [label="Metrics\\nvalue"];\n'
        '  n3 [label="set[Plugin]\\n(2 elements)"];\n'
        '  n4 [label="Subcontext[Handler]\\nsubcontext"];\n'
        f'  n5 [label="Factory[Session]\\nfactory {HERE}.Session"];\n'
        f'  n6 [label="Pool\\nresource {HERE}.open_pool"];\n'
        '  n7 [label="Plugin@main\\nref Metrics"];\n'
        f'  n8 [label="App\\n{HERE}.App", style=bold];\n'
        "  n1 -> n0;\n"
        "  n3 -> n1;\n"
        "  n3 -> n2;\n"
        "  n4 -> n1;\n"
        "  n5 -> n1;\n"
        "  n6 -> n1;\n"
        "  n7 -> n2;\n"
        "  n8 -> n1;\n"
        "  n8 -> n3;\n"
        "  n8 -> n4;\n"
        "  n8 -> n5;\n"
        "  n8 -> n6;\n"
        "  n8 -> n7;\n"
        "}\n"
    )
    # the plan of a run is a plan: a local step has a node of its own kind
    step = plan.step(key(Subcontext[Handler]))
    assert step is not None and step.subplan is not None
    assert step.subplan.to_dot().splitlines()[3:7] == [
        '  n0 [label="Database\\n(imported)", style=dashed];',
        '  n1 [label="str@request\\n(local)"];',
        f'  n2 [label="Handler\\n{HERE}.Handler", style=bold];',
        "  n2 -> n0;",
    ]


def test_a_quote_in_the_name_of_a_key_is_escaped_in_the_graph() -> None:
    module = ModuleDef()
    module.make(str).named('say "hi"\\now').using().value("x")
    dot = planned(module, Activation.empty(), key(str, 'say "hi"\\now')).to_dot()
    assert '  n0 [label="str@say \\"hi\\"\\\\now\\nvalue", style=bold];\n' in dot


def test_what_a_binding_does_is_rendered_for_every_implementation() -> None:
    run = ModuleDef().freeze()
    functoid = Functoid.of(tune)
    lifecycle = Lifecycle.make(open_pool, close_pool)
    assert implementation_string(ValueImpl(1)) == "value"
    assert implementation_string(FunctoidImpl(functoid)) == f"{HERE}.tune(Database, Config)"
    assert implementation_string(ResourceImpl(lifecycle)) == (
        f"resource {HERE}.open_pool(Database)"
    )
    assert implementation_string(RefImpl(key(Metrics), False)) == "ref Metrics"
    assert implementation_string(RefImpl(key(Metrics), True)) == "weak ref Metrics"
    assert implementation_string(FactoryImpl(functoid, Database)) == (
        f"factory {HERE}.tune(Database, Config)"
    )
    assert implementation_string(SubcontextImpl(run, (), key(Handler))) == "subcontext of Handler"
    assert implementation_string(SubcontextImpl(run, (key(int), key(str)), key(Handler))) == (
        "subcontext of Handler (local: int, str)"
    )


# ---- what a plan says about itself ----


async def connect() -> Database:
    return Database(Config(), logging.getLogger())


async def a_session(database: Database, user: str) -> Session:
    return Session(database, user)


async def close_later(pool: Pool) -> None:
    assert pool


async def tune_later(database: Database) -> Database:
    return database


def test_a_plan_is_asynchronous_when_one_of_its_calls_is() -> None:
    plan, _ = the_plan()
    assert not plan.is_async

    def is_async(module: ModuleDef, *roots: type[object]) -> bool:
        return planned(module, Activation.empty(), *roots).is_async

    made = ModuleDef()
    made.make(Database).using().func(connect)
    made.make(Cache).using().type(Cache)
    assert is_async(made, Database) and not is_async(made, Cache)
    # a resource whose release alone is asynchronous
    released = ModuleDef()
    released.make(Pool).using().from_resource(Lifecycle.make(Pool, close_later))
    assert is_async(released, Pool)
    modified = ModuleDef()
    modified.make(Database).using().value(Database(Config(), logging.getLogger()))
    modified.modify(Database).by(tune_later)
    assert is_async(modified, Database)
    element = ModuleDef()
    element.many(Database).add_func(connect)
    assert planned(element, Activation.empty(), key(set[Database])).is_async
    # a factory is made at once, whatever it makes later
    factory = ModuleDef()
    factory.make(Factory[Session]).using().factory_func(a_session)
    factory.make(Database).using().value(Database(Config(), logging.getLogger()))
    assert not is_async(factory, Factory[Session])
    # the plan of a run is asynchronous by itself; the plan that holds the subcontext is not
    run = ModuleDef()
    run.make(Database).using().func(connect)
    outer = ModuleDef()
    outer.make_subcontext(Database).with_submodule(run)
    plan = planned(outer, Activation.empty(), Subcontext[Database])
    assert not plan.is_async
    assert plan.steps[0].subplan is not None and plan.steps[0].subplan.is_async
