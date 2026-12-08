"""The roles that come with the launcher: ``:help``, ``:all-tasks`` and ``:all-roles``."""

import asyncio
import typing

import pytest

from izumi.distage import ModuleDef, PlanningError, cli
from izumi.distage.roles import (
    ALL_ROLES_DESCRIPTOR,
    ALL_TASKS_DESCRIPTOR,
    BUNDLED_ROLES,
    HELP_DESCRIPTOR,
    RoleAppError,
    RoleAppFailures,
    RoleAppMain,
    RoleDescriptor,
    RoleKind,
    RoleService,
    RolesInfo,
    RoleTag,
    RoleTask,
    Stop,
)
from tests.roles.support import (
    SYNC,
    Background,
    Flavour,
    Journal,
    NothingToStop,
    Repo,
    SyncService,
    SyncTask,
    Unprintable,
    UnprintableRoleError,
    World,
    cancel_launch,
    declare_task,
    descriptor,
    fail,
    launch,
    must_launch,
    observed,
    reached,
    refused,
)


def bundled() -> ModuleDef:
    module = ModuleDef()
    module.include(BUNDLED_ROLES)
    return module


# Upstream "run every custom task exactly once with shared arguments via all-tasks" and "start and
# stop every custom service exactly once with shared arguments via all-roles".
def test_all_tasks_and_all_roles_run_every_role_in_the_order_of_declaration(
    flavour: Flavour,
) -> None:
    journal = Journal()
    module = bundled()
    flavour.task(module, journal, "run-all-task-b")
    flavour.service(module, journal, "run-all-service-b")
    flavour.task(module, journal, "run-all-task-a")
    flavour.service(module, journal, "run-all-service-a")
    app = RoleAppMain(module)

    # in the order of the declaration, which is not that of the names
    must_launch(app, ":all-tasks", "x", "y")
    assert journal.events == ["task run-all-task-b(x,y)", "task run-all-task-a(x,y)"]

    journal.reset()
    must_launch(app, ":all-roles", "x")
    assert journal.events == [
        "start run-all-service-b(x)",
        "start run-all-service-a(x)",
        "stop run-all-service-a",
        "stop run-all-service-b",
    ]

    # both, and a role that is named as well runs twice
    journal.reset()
    must_launch(app, ":all-roles", ":run-all-task-a", "own", ":all-tasks", "shared")
    assert journal.events == [
        "task run-all-task-a(own)",
        "task run-all-task-b(shared)",
        "task run-all-task-a(shared)",
        "start run-all-service-b()",
        "start run-all-service-a()",
        "stop run-all-service-a",
        "stop run-all-service-b",
    ]

    # options are not passed on: the bundled roles declare none
    refused(app, [":all-tasks", "-f"], 'the arguments of the role :all-tasks: unknown option "f"')


def test_the_order_of_many_roles_is_that_of_their_declaration() -> None:
    # more roles than a set of entries would keep in order by chance
    journal = Journal()
    module = bundled()
    ids = [f"role-{number * 7919 % 101}" for number in range(40)]
    for id in ids:
        SYNC.task(module, journal, id)
        SYNC.service(module, journal, f"{id}-service")

    must_launch(RoleAppMain(module), ":all-tasks", ":all-roles")

    assert journal.events == [
        *(f"task {id}()" for id in ids),
        *(f"start {id}-service()" for id in ids),
        *(f"stop {id}-service" for id in reversed(ids)),
    ]


def test_a_service_without_a_stop_function_among_all_roles(flavour: Flavour) -> None:
    journal = Journal()
    module = bundled()
    flavour.service(module, journal, "s")
    tag = RoleTag(descriptor("n"), RoleKind.SERVICE)
    module.make(RoleService).named("n").annotated(tag).using().value(NothingToStop(journal, "n"))

    must_launch(RoleAppMain(module), ":all-roles")

    assert journal.events == ["start s()", "start n", "stop s"]


def test_a_role_with_several_bindings_runs_once_and_an_absent_one_is_left_out() -> None:
    journal = Journal()
    module = bundled()
    declare_task(module, SyncTask(journal, "default", None), "variants")
    declare_task(module, SyncTask(journal, "prod", None), "variants", tags=[Repo.Prod])
    tag = RoleTag(descriptor("dummy-only"), RoleKind.TASK)
    module.make(RoleTask).named("d").annotated(tag).tagged(Repo.Dummy).using().value(
        SyncTask(journal, "dummy-only", None)
    )
    SYNC.task(module, journal, "plain")
    app = RoleAppMain(module)

    must_launch(app, "-u", "repo:prod", ":all-tasks")
    assert journal.events == ["task prod()", "task plain()"]

    journal.reset()
    must_launch(app, "-u", "repo:dummy", ":all-tasks")
    assert journal.events == ["task default()", "task dummy-only()", "task plain()"]

    # with the axis open it cannot be said which roles there are
    result = refused(app, [":all-tasks"], "repo")
    assert isinstance(result.error, PlanningError)


def test_a_task_of_the_lot_that_fails_ends_the_run(flavour: Flavour) -> None:
    journal = Journal()
    boom = ValueError("boom")
    module = bundled()
    flavour.task(module, journal, "a")
    flavour.task(module, journal, "b", work=lambda _: fail(boom)())
    flavour.task(module, journal, "c")

    error = launch(RoleAppMain(module), ":all-tasks").raised(RoleAppError)

    assert str(error) == "the task :all-tasks failed: task :b: ValueError: boom"
    inner = error.__cause__
    assert isinstance(inner, RoleAppError) and inner.__cause__ is boom
    assert journal.events == ["task a()", "task b()"]


def test_a_service_of_the_lot_that_fails_to_start_stops_those_that_run(flavour: Flavour) -> None:
    journal = Journal()
    module = bundled()
    flavour.service(module, journal, "a")
    flavour.service(module, journal, "b", on_stop=fail(RuntimeError("stuck")))
    flavour.service(module, journal, "c", on_start=fail(ValueError("boom")))
    flavour.service(module, journal, "d")

    error = launch(RoleAppMain(module), ":all-roles").raised(RoleAppError)

    assert str(error).startswith(
        "the service :all-roles failed to start: service :c: ValueError: boom\n"
        "service :b: RuntimeError: stuck"
    )
    inner = error.__cause__
    assert isinstance(inner, RoleAppFailures)
    assert [str(failure) for failure in inner.exceptions] == [
        "service :c: ValueError: boom",
        "service :b: RuntimeError: stuck",
    ]
    assert journal.events == ["start a()", "start b()", "start c()", "stop b", "stop a"]


def test_services_of_the_lot_that_fail_to_stop_are_all_reported(flavour: Flavour) -> None:
    journal = Journal()
    module = bundled()
    flavour.service(module, journal, "a", on_stop=fail(RuntimeError("stuck")))
    flavour.service(module, journal, "b")
    flavour.service(module, journal, "c", on_stop=fail(RuntimeError("jammed")))

    error = launch(RoleAppMain(module), ":all-roles").raised(RoleAppError)

    assert str(error).startswith(
        "the service :all-roles failed to stop: service :c: RuntimeError: jammed\n"
        "service :a: RuntimeError: stuck"
    )
    assert journal.events[3:] == ["stop c", "stop b", "stop a"]


@pytest.mark.parametrize(
    "unprintable", [Unprintable(), UnprintableRoleError()], ids=["foreign", "own"]
)
def test_an_exception_without_a_text_does_not_keep_the_services_of_the_lot_from_stopping(
    flavour: Flavour, unprintable: Exception
) -> None:
    name = type(unprintable).__name__
    journal = Journal()
    module = bundled()
    flavour.service(module, journal, "earlier")
    flavour.service(module, journal, "later", on_stop=fail(unprintable))
    flavour.task(module, journal, "t", work=lambda _: fail(unprintable)())

    error = launch(RoleAppMain(module), ":all-roles").raised(RoleAppError)

    assert str(error) == f"the service :all-roles failed to stop: service :later: {name}"
    assert journal.events == ["start earlier()", "start later()", "stop later", "stop earlier"]

    task = launch(RoleAppMain(module), ":all-tasks").raised(RoleAppError)
    assert str(task) == f"the task :all-tasks failed: task :t: {name}"


def test_a_cancellation_is_delivered_between_two_roles_of_the_lot_that_never_wait() -> None:
    journal = Journal()
    module = bundled()
    SYNC.task(module, journal, "t1", work=lambda _: cancel_launch())
    SYNC.task(module, journal, "t2")
    SYNC.service(module, journal, "s1", on_start=cancel_launch)
    SYNC.service(module, journal, "s2")

    async def tasks() -> None:
        running = Background(RoleAppMain(module), ":all-tasks")
        assert isinstance(await running.outcome(), asyncio.CancelledError)

    observed(tasks)
    assert journal.events == ["task t1()"]

    journal.reset()

    async def services() -> None:
        running = Background(RoleAppMain(module), ":all-roles")
        assert isinstance(await running.outcome(), asyncio.CancelledError)

    observed(services)
    assert journal.events == ["start s1()", "stop s1"]


def test_all_roles_cancelled_while_a_service_starts_stops_those_that_run() -> None:
    journal = Journal()

    async def scenario() -> None:
        waiting, never = asyncio.Event(), asyncio.Event()

        class Slow(RoleService):
            @typing.override
            async def start(self, args: cli.EntrypointArgs) -> Stop:
                journal.add("start slow")
                waiting.set()
                await never.wait()
                raise AssertionError("the service was let go")

        module = bundled()
        SYNC.service(module, journal, "first")
        tag = RoleTag(descriptor("slow"), RoleKind.SERVICE)
        module.make(RoleService).named("slow").annotated(tag).using().value(Slow())
        SYNC.service(module, journal, "last")
        running = Background(RoleAppMain(module), ":all-roles")
        await reached(waiting, "the service")

        running.task.cancel()

        assert isinstance(await running.outcome(), asyncio.CancelledError)
        assert journal.events == ["start first()", "start slow", "stop first"]

    observed(scenario)


def test_a_second_cancellation_does_not_keep_the_other_services_of_the_lot_from_stopping() -> None:
    journal = Journal()

    async def scenario() -> None:
        up, waiting, never = asyncio.Event(), asyncio.Event(), asyncio.Event()

        class Stubborn(RoleService):
            @typing.override
            def start(self, args: cli.EntrypointArgs) -> Stop:
                journal.add("start stubborn")
                up.set()
                return self.stop

            async def stop(self) -> None:
                journal.add("stop stubborn")
                waiting.set()
                await never.wait()

        module = bundled()
        SYNC.service(module, journal, "first")
        tag = RoleTag(descriptor("stubborn"), RoleKind.SERVICE)
        module.make(RoleService).named("stubborn").annotated(tag).using().value(Stubborn())
        running = Background(RoleAppMain(module), ":all-roles")
        await reached(up, "the services to start")

        running.task.cancel()
        await reached(waiting, "the stop that waits")
        running.task.cancel()

        assert isinstance(await running.outcome(), asyncio.CancelledError)
        assert journal.events == ["start first()", "start stubborn", "stop stubborn", "stop first"]

    observed(scenario)


def test_help_prints_the_options_the_roles_and_the_axes() -> None:
    journal = Journal()
    module = bundled()
    SYNC.task(module, journal, "seed")
    notes = "Notes:\n\n  * listens on all interfaces by default"
    tag = RoleTag(RoleDescriptor("api", doc="serve the API", notes=notes), RoleKind.SERVICE)
    module.make(RoleService).named("api").annotated(tag).using().value(
        SyncService(journal, "api", None, None)
    )
    module.make(int).tagged(Repo.Prod, World.Mock).using().value(1)
    tenant = cli.arg("tenant", "the tenant to serve", "<name>", short="t")
    app = RoleAppMain(module, name="shop", version="1.2", options=cli.ParserDef(tenant))

    result = must_launch(app, ":help")

    # some lines of the help consist of indentation only, as upstream's do
    assert result.stdout.split("\n") == [
        "shop 1.2",
        "",
        "General commandline format:",
        "",
        "  * shop [launcher options] [:role-name [role options] -- <role-args>]",
        "",
        "  Options:",
        "  ",
        "    -ll {trace|debug|info|warn|error|critical}, "
        "--log-level-root={trace|debug|info|warn|error|critical}",
        "        root log level",
        "    ",
        "    -lf {text|json}, --log-format={text|json}",
        "        log format",
        "    ",
        "    -u <axis>:<choice>, --use=<axis>:<choice>",
        "        activate a choice on functionality axis",
        "    ",
        "    -t <name>, --tenant=<name>",
        "        the tenant to serve",
        "",
        "Notes:",
        "",
        "  * Example:",
        "",
        "    shop :help :my-role -- my-role-arg :role2",
        "",
        "Available functionality choices:",
        "",
        "  - repo: prod, dummy",
        "  - world: real, mock",
        "",
        ":all-roles <args>",
        "",
        "  run all services of the application (but not the bundled ones), "
        "each with these arguments",
        "",
        ":all-tasks <args>",
        "",
        "  run all tasks of the application (but not the bundled ones), each with these arguments",
        "",
        ":api",
        "",
        "  serve the API",
        "",
        "  Notes:",
        "  ",
        "    * listens on all interfaces by default",
        "",
        ":help",
        "",
        "  show commandline help",
        "",
        ":seed [options] <args>",
        "",
        "  the role seed",
        "",
        "  Options:",
        "  ",
        "    -p <n>, --port=<n>",
        "        the port",
        "    ",
        "    -f, -force",
        "        do it anyway",
        "",
        "",
    ]
    assert journal.events == []


def test_help_of_an_application_without_a_name_axes_or_options() -> None:
    result = must_launch(RoleAppMain(BUNDLED_ROLES), ":help")

    assert result.stdout.startswith(
        "role application launcher\n\nGeneral commandline format:\n\n"
        "  * launcher [launcher options]"
    )
    assert "Available functionality choices" not in result.stdout
    assert "    launcher :help :my-role -- my-role-arg :role2\n\n:all-roles" in result.stdout

    named = must_launch(RoleAppMain(BUNDLED_ROLES, name="shop"), ":help")
    assert named.stdout.startswith("shop\n\nGeneral commandline format:\n\n  * shop [launcher")


def test_the_bundled_roles_are_there_only_when_included() -> None:
    journal = Journal()
    module = ModuleDef()
    SYNC.task(module, journal, "t")
    refused(RoleAppMain(module), [":help"], "unknown roles: help", "[ ] t, task")

    seen: list[RolesInfo] = []

    def inspecting(info: RolesInfo) -> RoleTask:
        seen.append(info)
        return SyncTask(journal, "i", None)

    with_info = bundled()
    tag = RoleTag(descriptor("i"), RoleKind.TASK)
    with_info.make(RoleTask).named("i").annotated(tag).using().func(inspecting)
    must_launch(RoleAppMain(with_info), ":i")

    (info,) = seen
    assert [role.descriptor.id for role in info.available if role.bundled] == [
        "all-roles",
        "all-tasks",
        "help",
    ]
    assert [role.descriptor.id for role in info.available if not role.bundled] == ["i"]
    descriptors = [role.descriptor for role in info.available if role.bundled]
    assert descriptors == [ALL_ROLES_DESCRIPTOR, ALL_TASKS_DESCRIPTOR, HELP_DESCRIPTOR]
    kinds = [role.kind for role in info.available if role.bundled]
    assert kinds == [RoleKind.SERVICE, RoleKind.TASK, RoleKind.TASK]


def test_the_bundled_roles_are_not_among_the_roles_they_run() -> None:
    journal = Journal()
    module = bundled()
    SYNC.task(module, journal, "t")
    SYNC.service(module, journal, "s")

    result = must_launch(RoleAppMain(module), ":all-tasks", ":all-roles")

    # neither the help nor themselves
    assert journal.events == ["task t()", "start s()", "stop s"]
    assert result.stdout == ""
