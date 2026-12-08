"""
An example application of roles: a shop with a task and a service that share a database. The
tests launch it in their own process and as a program, ``python -m tests.roles.app``.
"""

import asyncio
import enum
from collections.abc import Iterator

from izumi.distage import Activation, Axis, Lifecycle, cli
from izumi.distage.roles import (
    BUNDLED_ROLES,
    RoleAppMain,
    RoleDescriptor,
    RoleModuleDef,
    RoleOutput,
    RoleService,
    RoleTask,
    ShutdownInitiator,
    Stop,
)


class Repo(Axis):
    Prod = enum.auto()
    Dummy = enum.auto()


class Console:
    """Prints what the roles say, at once: a test reads it while the program runs."""

    def __init__(self, output: RoleOutput) -> None:
        self._output = output

    def say(self, text: str) -> None:
        print(text, file=self._output.stream, flush=True)


class Database:
    """A component that both roles use."""

    def __init__(self, name: str) -> None:
        self.name = name


def connect(console: Console) -> Iterator[Database]:
    console.say("connect to postgres")
    yield Database("postgres")
    console.say("disconnect from postgres")


class Migrate(RoleTask):
    """A task: it does its work and ends."""

    descriptor = RoleDescriptor("migrate", doc="bring the schema to a version", free_args=True)

    def __init__(self, database: Database, console: Console) -> None:
        self.database = database
        self.console = console

    def start(self, args: cli.EntrypointArgs) -> None:
        self.console.say(f"migrate {self.database.name} to version {' '.join(args.free_args)}")


LISTEN = cli.arg("listen", "the address to listen on", "<host:port>", short="l")


class Api(RoleService):
    """A service: it runs until the application is stopped."""

    descriptor = RoleDescriptor("api", doc="serve the API", options=cli.ParserDef(LISTEN))

    def __init__(self, database: Database, console: Console) -> None:
        self.database = database
        self.console = console

    async def start(self, args: cli.EntrypointArgs) -> Stop:
        address = args.find_value(LISTEN)
        where = "the default address" if address is None else address.value
        self.console.say(f"serve {self.database.name} on {where}")
        return self.stop

    async def stop(self) -> None:
        self.console.say("stop serving")


class Worker(RoleService):
    """A service that ends the application itself when its work is done."""

    descriptor = RoleDescriptor("worker", doc="do the work and end the application")

    def __init__(self, shutdown: ShutdownInitiator, console: Console) -> None:
        self.shutdown = shutdown
        self.console = console

    def start(self, args: cli.EntrypointArgs) -> Stop:
        del args

        async def work() -> None:
            self.console.say("work")
            self.shutdown.initiate()  # done: the application may end

        working = asyncio.ensure_future(work())

        async def stop() -> None:
            await working
            self.console.say("stop")

        return stop


# How long the slow roles take, in seconds: long enough for a test to send a signal meanwhile.
SLOW = 1.0


class SlowTask(RoleTask):
    """A task that takes a while, so that a signal can arrive before it is done."""

    descriptor = RoleDescriptor("slow-task", doc="take a while")

    def __init__(self, console: Console) -> None:
        self.console = console

    async def start(self, args: cli.EntrypointArgs) -> None:
        del args
        self.console.say("the slow task runs")
        await asyncio.sleep(SLOW)
        self.console.say("the slow task is done")


class SlowService(RoleService):
    """A service that takes a while to start."""

    descriptor = RoleDescriptor("slow-service", doc="take a while to start")

    def __init__(self, console: Console) -> None:
        self.console = console

    async def start(self, args: cli.EntrypointArgs) -> Stop:
        del args
        self.console.say("the slow service starts")
        await asyncio.sleep(SLOW)
        self.console.say("the slow service runs")
        return lambda: self.console.say("the slow service stops")


class Stubborn(RoleService):
    """A service that does not stop."""

    descriptor = RoleDescriptor("stubborn", doc="refuse to stop")

    def __init__(self, console: Console) -> None:
        self.console = console

    def start(self, args: cli.EntrypointArgs) -> Stop:
        del args
        self.console.say("stubborn runs")
        return self.stop

    async def stop(self) -> None:
        self.console.say("stubborn does not stop")
        await asyncio.Event().wait()


class Broken(RoleTask):
    """A task that fails."""

    descriptor = RoleDescriptor("broken", doc="fail")

    def start(self, args: cli.EntrypointArgs) -> None:
        del args
        raise RuntimeError("out of stock")


def shop_module() -> RoleModuleDef:
    # The roles are declared next to the components they use.
    module = RoleModuleDef()
    module.make_role(Migrate)
    module.make_role(Api)
    module.make_role(Worker)
    module.make_role(SlowTask)
    module.make_role(SlowService)
    module.make_role(Stubborn)
    module.make_role(Broken)
    module.make(Console).using().type(Console)
    module.make(Database).tagged(Repo.Prod).using().from_resource(Lifecycle.from_generator(connect))
    module.make(Database).tagged(Repo.Dummy).using().value(Database("memory"))
    module.include(BUNDLED_ROLES)  # :help, :all-tasks, :all-roles
    return module


SHOP = RoleAppMain(shop_module(), name="shop", default_activation=Activation(Repo.Dummy))
