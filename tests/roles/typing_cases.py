"""
What the static signatures of roles promise.

This file is not run: mypy checks it with the rest of the tests, and it is clean under pyright in
strict mode. Every definition type-checks only if the signatures accept what the specification
says. What must be rejected stands in comments with the error that mypy reports for it, since a
suppression would hide whether it still is rejected.
"""

import io
import typing
from collections.abc import Awaitable, Sequence

from izumi.distage import Activation, Module, ModuleDef, Report, StandardAxis, cli
from izumi.distage.roles import (
    BUNDLED_ROLES,
    RoleAppMain,
    RoleDescriptor,
    RoleKind,
    RoleModuleDef,
    RoleOutput,
    RoleService,
    RoleTag,
    RoleTask,
    ShutdownInitiator,
    Stop,
)


class PlainTask(RoleTask):
    descriptor = RoleDescriptor("plain-task")

    def start(self, args: cli.EntrypointArgs) -> None:
        pass


class AsyncTask(RoleTask):
    descriptor = RoleDescriptor("async-task", doc="a task", notes="notes", free_args=True)

    async def start(self, args: cli.EntrypointArgs) -> None:
        pass


class PlainService(RoleService):
    descriptor = RoleDescriptor("plain-service", options=cli.ParserDef(cli.flag("verbose", "")))

    @typing.override
    def start(self, args: cli.EntrypointArgs) -> Stop:
        return self.stop

    def stop(self) -> None:
        pass


class AsyncService(RoleService):
    descriptor = RoleDescriptor("async-service")

    @typing.override
    async def start(self, args: cli.EntrypointArgs) -> Stop:
        return self.stop

    async def stop(self) -> None:
        pass


class NothingToStop(RoleService):
    descriptor = RoleDescriptor("nothing-to-stop")

    def start(self, args: cli.EntrypointArgs) -> None:
        pass


class MaybeStops(RoleService):
    descriptor = RoleDescriptor("maybe-stops")

    @typing.override
    async def start(self, args: cli.EntrypointArgs) -> Stop | None:
        return None


class NotARole:
    descriptor = RoleDescriptor("not-a-role")


def declarations(output: RoleOutput, shutdown: ShutdownInitiator) -> Module:
    module = RoleModuleDef()
    # tasks and services, plain and asynchronous, are declared alike
    module.make_role(PlainTask)
    module.make_role(AsyncTask)
    module.make_role(PlainService)
    module.make_role(AsyncService)
    module.make_role(NothingToStop)
    module.make_role(MaybeStops)
    # mypy: Value of type variable "T" of "make_role" of "RoleModuleDef" cannot be "NotARole"
    # module.make_role(NotARole)

    # the general case, with the ordinary DSL
    task: RoleTag = RoleTag.of(PlainTask)
    kind: RoleKind = task.kind
    module.make(PlainTask).named("other").annotated(task).tagged(
        StandardAxis.Repo.Prod
    ).using().type(PlainTask)
    module.make(RoleService).annotated(RoleTag.of(AsyncService)).using().type(AsyncService)
    module.include(BUNDLED_ROLES)

    print(kind, file=output.stream)
    colors: bool = output.colors
    shutdown.initiate()
    shutdown.initiate(ValueError("the listener died"))
    # mypy: Argument 1 to "initiate" of "ShutdownInitiator" has incompatible type
    # "KeyboardInterrupt"; expected "Exception | None"
    # shutdown.initiate(KeyboardInterrupt())
    print(colors)
    return module.freeze()


def applications(module: ModuleDef, frozen: Module, argv: Sequence[str]) -> None:
    bare = RoleAppMain()
    app = RoleAppMain(
        module,
        frozen,
        name="shop",
        version="1.0",
        default_activation=Activation(StandardAxis.Repo.Prod),
        required_roles=[cli.RoleArgs("plain-task", cli.EntrypointArgs.EMPTY)],
        options=cli.ParserDef(cli.arg("tenant", "the tenant to serve", "<name>")),
    )
    combined: Module = app.module
    required: tuple[cli.RoleArgs, ...] = app.required_roles
    name: str | None = app.name

    app.main()
    app.main(argv)
    app.run(argv)
    app.run(argv, stdout=io.StringIO(), stderr=io.StringIO(), exit_immediately=True)
    pending: Awaitable[None] = app.run_async(argv, exit_immediately=True)

    report: Report = app.check()
    narrowed: Report = app.check(
        roles="* -plain-task",
        exclude_activations="repo:dummy",
        provided=[str],
        budget=1000,
        allow_unused=True,
    )
    print(bare, combined, required, name, pending)
    print(report, narrowed)
