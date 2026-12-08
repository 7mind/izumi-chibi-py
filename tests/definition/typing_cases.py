"""
What the static signatures of the definition layer promise.

This file is not run: mypy checks it with the rest of the tests, and it is clean under pyright in
strict mode. Every assignment type-checks only if the DSL infers what the specification says. What
must be rejected stands in comments with the error that mypy reports for it, since a suppression
would hide whether it still is rejected.
"""

import contextlib
from collections.abc import AsyncIterator, Iterator

from izumi.distage import (
    Activation,
    DIKey,
    Factory,
    Functoid,
    Lifecycle,
    Module,
    ModuleDef,
    PlannerInput,
    Roots,
    StandardAxis,
    Subcontext,
)
from izumi.distage.dsl import MakeDSL, ModifyDSL, SetDSL, SubcontextDSL, UsingDSL
from izumi.distage.lifecycle import Acquired

Repo = StandardAxis.Repo
Mode = StandardAxis.Mode


class Service:
    pass


class ServiceImpl(Service):
    def __init__(self, url: str) -> None:
        self.url = url


class Other:
    pass


class Plugin:
    pass


class Session:
    def __init__(self, service: Service, user: str) -> None:
        self.service = service
        self.user = user


def make_impl(url: str) -> ServiceImpl:
    return ServiceImpl(url)


async def make_impl_async(url: str) -> ServiceImpl:
    return ServiceImpl(url)


def make_other() -> Other:
    return Other()


def close(service: Service) -> None:
    del service


async def close_async(service: Service) -> None:
    del service


@contextlib.contextmanager
def managed(url: str) -> Iterator[ServiceImpl]:
    yield ServiceImpl(url)


@contextlib.asynccontextmanager
async def managed_async(url: str) -> AsyncIterator[ServiceImpl]:
    yield ServiceImpl(url)


def generated(url: str) -> Iterator[ServiceImpl]:
    yield ServiceImpl(url)


async def generated_async(url: str) -> AsyncIterator[ServiceImpl]:
    yield ServiceImpl(url)


def takes_any_key(key: DIKey[object]) -> None:
    del key


def takes_any_functoid(functoid: Functoid[object]) -> None:
    del functoid


def takes_any_lifecycle(lifecycle: Lifecycle[object]) -> None:
    del lifecycle


def keys() -> None:
    key: DIKey[Service] = DIKey.of(Service)
    named: DIKey[Service] = DIKey.of(Service, "main").named("other")
    generic: DIKey[set[Plugin]] = DIKey.of(set[Plugin])
    tpe: type[Service] = key.tpe
    del named, generic, tpe
    # DIKey.of(Other) is no DIKey[Service]:
    #   wrong: DIKey[Service] = DIKey.of(Other)
    #   error: Argument 1 to "of" of "DIKey" has incompatible type "type[Other]"; expected "type[Service]"


def covariance() -> None:
    """
    DIKey, Functoid and Lifecycle are covariant: what gives an implementation gives its base.

    The values are declared first: an expression such as ``takes_any_key(DIKey.of(Service))`` would
    type-check for an invariant DIKey too, because the checker infers DIKey[object] for it.
    """
    impl_key: DIKey[ServiceImpl] = DIKey.of(ServiceImpl)
    takes_any_key(impl_key)
    base_key: DIKey[Service] = impl_key
    any_keys: tuple[DIKey[object], ...] = (impl_key, base_key)

    impl_functoid: Functoid[ServiceImpl] = Functoid.of(make_impl)
    takes_any_functoid(impl_functoid)
    base_functoid: Functoid[Service] = impl_functoid

    impl_lifecycle: Lifecycle[ServiceImpl] = Lifecycle.from_factory(make_impl)
    takes_any_lifecycle(impl_lifecycle)
    base_lifecycle: Lifecycle[Service] = impl_lifecycle
    impl_acquired: Acquired[ServiceImpl] = Acquired(ServiceImpl("url"), None, None)
    base_acquired: Acquired[Service] = impl_acquired
    del any_keys, base_functoid, base_lifecycle, base_acquired
    # and not contravariant:
    #   wrong: DIKey[ServiceImpl] = base_key
    #   error: Incompatible types in assignment (expression has type "DIKey[Service]", variable has type "DIKey[ServiceImpl]")


def functoids() -> None:
    of_class: Functoid[ServiceImpl] = Functoid.of(ServiceImpl)
    of_function: Functoid[ServiceImpl] = Functoid.of(make_impl)
    # an async function gives a functoid of what it returns, not of a coroutine
    of_async: Functoid[ServiceImpl] = Functoid.of(make_impl_async)
    of_lambda: Functoid[int] = Functoid.of(lambda: 1)
    pure: Functoid[str] = Functoid.pure("value")
    mapped: Functoid[str] = of_function.map(lambda service: service.url)
    annotated: Functoid[ServiceImpl] = of_function.annotate_arg("url", "main")
    extended: Functoid[ServiceImpl] = annotated.add_dependency(DIKey.of(Other), DIKey.of(Service))
    dependencies: tuple[DIKey[object], ...] = extended.dependencies()
    made: ServiceImpl = of_class.call({"url": "x"})
    del of_async, of_lambda, pure, mapped, dependencies, made
    # the function of map receives the result of the functoid:
    #   of_function.map(lambda service: service.nope)
    #   error: "ServiceImpl" has no attribute "nope"


def lifecycles() -> None:
    made: Lifecycle[ServiceImpl] = Lifecycle.make(make_impl, close)
    made_async: Lifecycle[ServiceImpl] = Lifecycle.make(make_impl_async, close_async)
    pure: Lifecycle[int] = Lifecycle.pure(1)
    factory: Lifecycle[ServiceImpl] = Lifecycle.from_factory(make_impl)
    factory_async: Lifecycle[ServiceImpl] = Lifecycle.from_factory(make_impl_async)
    manager: Lifecycle[ServiceImpl] = Lifecycle.from_context_manager(managed)
    manager_async: Lifecycle[ServiceImpl] = Lifecycle.from_async_context_manager(managed_async)
    generator: Lifecycle[ServiceImpl] = Lifecycle.from_generator(generated)
    generator_async: Lifecycle[ServiceImpl] = Lifecycle.from_generator(generated_async)
    acquire: Functoid[Acquired[ServiceImpl]] = made.acquire
    acquired: Acquired[ServiceImpl] = acquire.call({"url": "x"})
    value: ServiceImpl = acquired.value
    del made_async, pure, factory, factory_async, manager, manager_async
    del generator, generator_async, value
    # the release function receives what was acquired:
    #   Lifecycle.make(make_other, close)
    #   error: Argument 1 to "make" of "Lifecycle" has incompatible type "Callable[[], Other]"; expected "Callable[..., Coroutine[Any, Any, Service]]"


def make_definitions(module: ModuleDef) -> None:
    make: MakeDSL[Service] = module.make(Service)
    shaped: MakeDSL[Service] = (
        make.named("main")
        .tagged(Repo.Prod, Mode.Test)
        .aliased(Other)
        .aliased(DIKey.of(Other, "x"))
        .annotated("anything", 1)
    )
    using: UsingDSL[Service] = shaped.using()
    using.value(ServiceImpl("url"))
    module.make(Service).using().type(ServiceImpl)
    module.make(Service).using().func(make_impl)
    module.make(Service).using().func(make_impl_async)
    module.make(Service).using().functoid(Functoid.of(make_impl))
    module.make(Service).using().from_resource(Lifecycle.from_generator(generated))
    module.make(Service).using().ref(ServiceImpl)
    module.make(Service).using().ref(ServiceImpl, "replica")
    module.make(Service).using().ref(DIKey.of(ServiceImpl, "replica"))
    # an implementation of another type is rejected:
    #   module.make(Service).using().value(Other())
    #   error: Argument 1 to "value" of "UsingDSL" has incompatible type "Other"; expected "Service"
    #   module.make(Service).using().type(Other)
    #   error: Argument 1 to "type" of "UsingDSL" has incompatible type "type[Other]"; expected "type[Service]"
    #   module.make(Service).using().func(make_other)
    #   error: Argument 1 to "func" of "UsingDSL" has incompatible type "Callable[[], Other]"; expected "Callable[..., Service] | Callable[..., Awaitable[Service]]"
    #   module.make(Service).using().functoid(Functoid.of(make_other))
    #   error: Argument 1 to "of" of "Functoid" has incompatible type "Callable[[], Other]"; expected "Callable[..., Coroutine[Any, Any, Service]]"
    #   module.make(Service).using().ref(Other)
    #   error: Argument 1 to "ref" of "UsingDSL" has incompatible type "type[Other]"; expected "type[Service] | DIKey[Service]"
    # a tag is a choice of an axis:
    #   module.make(Service).tagged("prod")
    #   error: Argument 1 to "tagged" of "MakeDSL" has incompatible type "str"; expected "Axis"
    # every method of using() finishes the definition and returns nothing:
    #   module.make(Service).using().type(ServiceImpl).named("late")
    #   error: "type" of "UsingDSL" does not return a value (it only ever returns None)


def factories(module: ModuleDef) -> None:
    def open_session(service: Service, user: str) -> Session:
        return Session(service, user)

    key: DIKey[Factory[Session]] = DIKey.of(Factory[Session])
    module.make(Factory[Session]).using().factory_type(Session)
    module.make(Factory[Session]).named("func").using().factory_func(open_session)
    del key
    # a factory is bound to a key Factory[X], with an X:
    #   module.make(Session).using().factory_type(Session)
    #   error: Invalid self argument "UsingDSL[Session]" to attribute function "factory_type" with type "Callable[[UsingDSL[Factory[X]], type[X]], None]"
    #   module.make(Factory[Session]).using().factory_type(Other)
    #   error: Argument 1 to "factory_type" of "UsingDSL" has incompatible type "type[Other]"; expected "type[Session]"


def sets(module: ModuleDef) -> None:
    class Extra(Plugin):
        pass

    plugins: SetDSL[Plugin] = module.many(Plugin)
    filled: SetDSL[Plugin] = (
        plugins.named("main")
        .add_value(Extra())
        .add_type(Extra)
        .tagged(Repo.Prod)
        .add_func(Extra)
        .add_functoid(Functoid.of(Extra))
        .ref(Extra)
        .ref(DIKey.of(Plugin, "one"))
        .weak(Extra, "weak")
        .weak(DIKey.of(Extra))
        .tagged(Mode.Test)
    )
    key: DIKey[set[Plugin]] = DIKey.of(set[Plugin])
    del filled, key
    # an element of another type is rejected:
    #   module.many(Plugin).add_value(Other())
    #   error: Argument 1 to "add_value" of "SetDSL" has incompatible type "Other"; expected "Plugin"
    #   module.many(Plugin).add_type(Other)
    #   error: Argument 1 to "add_type" of "SetDSL" has incompatible type "type[Other]"; expected "type[Plugin]"


def modifications(module: ModuleDef) -> None:
    def rename(service: Service, url: str) -> Service:
        del service
        return ServiceImpl(url)

    modify: ModifyDSL[Service] = module.modify(Service).named("main").tagged(Repo.Prod)
    modify.by(rename)
    module.modify(Service).by(Functoid.of(rename))
    # A lambda is accepted too, and mypy infers nothing wrong with it; pyright in strict mode
    # reports its parameter as unknown, because `by` takes any parameters (Callable[..., T]):
    #   module.modify(Service).by(lambda service: service)
    # the result of the function replaces the component, so it has its type:
    #   module.modify(Service).by(make_other)
    #   error: Argument 1 to "by" of "ModifyDSL" has incompatible type "Callable[[], Other]"; expected "Callable[..., Service] | Callable[..., Awaitable[Service]] | Functoid[Service]"


def subcontexts(module: ModuleDef, request: ModuleDef) -> None:
    subcontext: SubcontextDSL[Session] = (
        module.make_subcontext(Session)
        .named("request")
        .tagged(Repo.Prod)
        .with_submodule(request)
        .local_dependency(str)
        .local_dependency(DIKey.of(Other, "x"))
    )
    key: DIKey[Subcontext[Session]] = DIKey.of(Subcontext[Session])
    del subcontext, key


def modules_roots_and_inputs(definition: ModuleDef) -> None:
    frozen: Module = definition.freeze()
    joined: Module = Module.of(definition, frozen) + definition + frozen
    overridden: Module = joined.overridden_by(definition).overridden_by(frozen)
    keys: tuple[DIKey[object], ...] = overridden.keys()
    definition.include(frozen)
    definition.include(definition)

    roots: Roots = Roots.target(Service, DIKey.of(Other, "x")) + Roots.everything() + Roots.empty()
    activation: Activation = Activation(Repo.Prod, Mode.Test).with_choices(Repo.Dummy)
    choice: StandardAxis.Repo | None = activation.choice_of(Repo)
    planner_input: PlannerInput = (
        PlannerInput([definition, frozen], roots, activation)
        .with_modules(definition, frozen)
        .with_roots(Roots.target(Service))
        .with_activation(Activation.empty())
    )
    target: PlannerInput = PlannerInput.target([frozen], Service, DIKey.of(Other))
    everything: PlannerInput = PlannerInput.everything((definition,))
    del keys, choice, planner_input, target, everything
    # an activation is made of choices, and choice_of gives a choice of the axis asked for:
    #   Activation("prod")
    #   error: Argument 1 to "Activation" has incompatible type "str"; expected "Axis"
    #   wrong: StandardAxis.Mode | None = activation.choice_of(Repo)
    #   error: Incompatible types in assignment (expression has type "Repo | None", variable has type "Mode | None")
