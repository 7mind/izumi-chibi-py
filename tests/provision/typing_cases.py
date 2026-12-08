"""
What the static signatures of provisioning promise.

This file is not run: mypy checks it with the rest of the tests, and it is clean under pyright in
strict mode. Every assignment type-checks only if the signatures infer what the specification
says. What must be rejected stands in comments with the error that mypy reports for it, since a
suppression would hide whether it still is rejected.
"""

from contextlib import AbstractAsyncContextManager, AbstractContextManager

from izumi.distage import (
    DIKey,
    Factory,
    Injector,
    Locator,
    Plan,
    PlannerInput,
    Subcontext,
)


class Service:
    pass


class ServiceImpl(Service):
    pass


class Session:
    def __init__(self, service: Service, user: str) -> None:
        self.service = service
        self.user = user


def describe(service: Service) -> str:
    return type(service).__name__


async def describe_async(service: Service) -> str:
    return type(service).__name__


def user_of(session: Session) -> str:
    return session.user


async def user_of_async(session: Session) -> str:
    return session.user


def locators(locator: Locator) -> None:
    service: Service = locator.get(Service)
    named: Service = locator.get(Service, "main")
    by_key: Service = locator.get(DIKey.of(Service, "main"))
    # what gives an implementation gives its base
    base: Service = locator.get(ServiceImpl)
    members: set[Service] = locator.get(set[Service])
    found: Service | None = locator.find(Service)
    present: bool = locator.has(Service) and locator.has(DIKey.of(Service), None)
    keys: tuple[DIKey[object], ...] = locator.keys()
    plan: Plan = locator.plan
    parent: Locator | None = locator.parent
    closed: bool = locator.closed
    ran: str = locator.run(describe)
    del service, named, by_key, base, members, found, present, keys, plan, parent, closed, ran
    # the component of a key is not the component of another type:
    #   wrong: Session = locator.get(Service)
    #   error: Incompatible types in assignment (expression has type "Service", variable has type "Session")
    # `find` may give None:
    #   wrong: Service = locator.find(Service)
    #   error: Incompatible types in assignment (expression has type "Service | None", variable has type "Service")


async def locators_async(locator: Locator) -> None:
    # a function declared with `async def` gives what it returns, not a coroutine
    awaited: str = await locator.run_async(describe_async)
    plain: str = await locator.run_async(describe)
    async with locator as entered:
        same: Locator = entered
    await locator.aclose()
    del awaited, plain, same


def context(locator: Locator) -> None:
    with locator as entered:
        same: Locator = entered
    locator.close()
    del same


def injectors(injector: Injector, plan: Plan, input: PlannerInput) -> None:
    locator: Locator = injector.produce(plan)
    ran: str = injector.produce_run(input, describe)
    child: Injector = Injector.inherit(locator)
    del ran, child


async def injectors_async(injector: Injector, plan: Plan, input: PlannerInput) -> None:
    locator: Locator = await injector.produce_async(plan)
    awaited: str = await injector.produce_run_async(input, describe_async)
    plain: str = await injector.produce_run_async(input, describe)
    del locator, awaited, plain


def factories(locator: Locator) -> None:
    factory: Factory[Session] = locator.get(Factory[Session])
    session: Session = factory.create("ann")
    by_name: Session = factory.create(user="ann")
    del session, by_name
    # a factory of sessions makes sessions:
    #   wrong: Service = factory.create("ann")
    #   error: Incompatible types in assignment (expression has type "Session", variable has type "Service")


async def factories_async(factory: Factory[Session]) -> None:
    session: Session = await factory.create_async("ann")
    del session


def subcontexts(locator: Locator) -> None:
    sub: Subcontext[Session] = locator.get(Subcontext[Session])
    given: Subcontext[Session] = sub.provide(Service, ServiceImpl()).provide(
        DIKey.of(str, "user"), "ann"
    )
    user: str = given.produce_run(user_of)
    manager: AbstractContextManager[Session] = given.produce()
    with given.produce() as session:
        produced: Session = session
    del user, manager, produced
    # That the value of a local dependency fits its key is not checked: for
    # `sub.provide(Service, "no service")` a checker infers the key of `object`.
    # the function receives what the subcontext makes:
    #   sub.produce_run(describe)
    #   error: Argument 1 to "produce_run" of "Subcontext" has incompatible type "Callable[[Service], str]"; expected "Callable[[Session], str]"


async def subcontexts_async(sub: Subcontext[Session]) -> None:
    awaited: str = await sub.produce_run_async(user_of_async)
    plain: str = await sub.produce_run_async(user_of)
    manager: AbstractAsyncContextManager[Session] = sub.produce_async()
    async with sub.produce_async() as session:
        produced: Session = session
    del awaited, plain, manager, produced
