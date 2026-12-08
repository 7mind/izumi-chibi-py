"""
What a launch does with a command line: which roles it starts, in which order and with which
arguments, and which command lines it refuses. Ported from the tests of the Go launcher.
"""

import enum
import io
import logging
import threading
import typing

import pytest

from izumi.distage import (
    Activation,
    Axis,
    DefinitionError,
    Functoid,
    Module,
    ModuleDef,
    PlanningError,
    cli,
)
from izumi.distage.roles import (
    BUNDLED_ROLES,
    ActivationInfo,
    AppInfo,
    RoleAppError,
    RoleAppMain,
    RoleDescriptor,
    RoleKind,
    RoleModuleDef,
    RoleOutput,
    RoleService,
    RolesInfo,
    RoleTag,
    RoleTask,
    ShutdownInitiator,
)
from tests.roles.support import (
    OPT_FORCE,
    OPT_PORT,
    SYNC,
    Flavour,
    Journal,
    Region,
    Repo,
    SyncService,
    SyncTask,
    World,
    declare_task,
    descriptor,
    here,
    launch,
    must_launch,
    refused,
    s,
    untyped,
)

# ---- launching ----


def test_the_roles_of_the_command_line_are_started_with_what_they_need(flavour: Flavour) -> None:
    journal = Journal()
    module = ModuleDef()
    flavour.resource(module, journal, "db")
    flavour.resource(module, journal, "cache", s("db"))
    flavour.resource(module, journal, "unused")
    flavour.task(module, journal, "migrate", s("db"))
    flavour.service(module, journal, "api", s("cache"))
    flavour.service(module, journal, "other", s("unused"))

    must_launch(RoleAppMain(module, name="test"), ":api", ":migrate")

    # the task runs first although the service is named first; what no selected role needs is
    # not made; everything is released in the reverse order
    assert journal.events == [
        "open db",
        "open cache",
        "task migrate()",
        "start api()",
        "stop api",
        "close cache",
        "close db",
    ]


def test_tasks_run_before_services_each_in_the_order_of_the_command_line(flavour: Flavour) -> None:
    journal = Journal()
    module = ModuleDef()
    for id in ("t1", "t2"):
        flavour.task(module, journal, id)
    for id in ("s1", "s2", "s3"):
        flavour.service(module, journal, id)

    must_launch(
        RoleAppMain(module),
        *(":s2", "--port=1", "x", ":t2", "-f", ":s1", ":t1", "-p", "2", "--", "-free", ":s3"),
    )

    assert journal.events == [
        "task t2(-f)",
        "task t1(-free,p=2)",
        "start s2(x,port=1)",
        "start s1()",
        "start s3()",
        "stop s3",
        "stop s1",
        "stop s2",
    ]


def test_a_role_reads_its_options_by_either_name() -> None:
    seen: list[tuple[str | None, bool]] = []

    def read(args: cli.EntrypointArgs) -> None:
        port = args.find_value(OPT_PORT)
        seen.append((None if port is None else port.value, args.has_flag(OPT_FORCE)))

    module = ModuleDef()
    SYNC.task(module, Journal(), "read", work=read)

    must_launch(RoleAppMain(module), ":read", "-p", "8080", "--force")

    assert seen == [("8080", True)]


def test_required_roles_run_after_those_of_the_command_line_and_once(flavour: Flavour) -> None:
    always = cli.RoleArgs(
        "always", cli.EntrypointArgs(raw=(), flags=(), values=(), free_args=("default",))
    )
    required = [always, cli.RoleArgs("always", cli.EntrypointArgs.EMPTY)]

    journal = Journal()
    module = ModuleDef()
    for id in ("always", "extra"):
        flavour.task(module, journal, id)
    flavour.service(module, journal, "svc")
    app = RoleAppMain(module, required_roles=required)
    must_launch(app, ":extra")
    assert journal.events == ["task extra()", "task always(default)"]

    # named on the command line, the role takes its arguments from there
    journal.reset()
    must_launch(app, ":always", "mine", ":extra")
    assert journal.events == ["task always(mine)", "task extra()"]

    # the required roles alone are enough to launch
    journal.reset()
    must_launch(app)
    assert journal.events == ["task always(default)"]


def test_a_command_line_that_is_refused_constructs_nothing() -> None:
    journal = Journal()
    module = ModuleDef()
    SYNC.task(module, journal, "known")
    SYNC.service(module, journal, "svc")
    strict = RoleTag(RoleDescriptor("strict"), RoleKind.TASK)
    module.make(RoleTask).named("strict").annotated(strict).using().value(
        SyncTask(journal, "strict", None)
    )
    module.make(int).tagged(Repo.Prod).using().value(1)
    app = RoleAppMain(module)

    cases: list[tuple[list[str], list[str]]] = [
        (
            [":nope", ":known", ":neither"],
            [
                "unknown roles: nope, neither",
                "Available roles:\n[ ] known, task RoleTask@known, defined at roles/support.py:",
                "[ ] svc, service RoleService@svc",
            ],
        ),
        ([], ["no roles selected to launch", "`:roleName`", "Available roles:\n[ ] known"]),
        (["-u", "repo:prod"], ["no roles selected to launch"]),
        (
            [":known", ":svc", ":known"],
            [
                "duplicated roles: known",
                "General commandline format:",
                "ROLE is :role-name [OPTION...] [--] [<role-argument>...]",
            ],
        ),
        (
            ["-x", ":known"],
            ['the arguments before the first role: unknown option "x"', "Try ':help'"],
        ),
        (
            ["stray", ":known"],
            ["the arguments before the first role: unexpected arguments: stray"],
        ),
        (["-u", ":known"], ["the option -u, --use needs a value"]),
        (
            [":known", "--nope=1"],
            ['the arguments of the role :known: unknown option "nope"', "Try ':help'"],
        ),
        (
            [":known", "-p"],
            ["the arguments of the role :known: the option -p, --port needs a value"],
        ),
        ([":known", "-f", "x"], ['the flag -f, -force takes no value, but was given "x"']),
        ([":strict", "free"], ["the arguments of the role :strict: unexpected arguments: free"]),
        ([":strict", "-f"], ['the arguments of the role :strict: unknown option "f"']),
        (
            ["-ll", "loud", ":known"],
            ['unknown log level "loud" (levels: trace, debug, info, warn, error, critical)'],
        ),
        (["--log-format=xml", ":known"], ['unknown log format "xml" (formats: text, json)']),
    ]
    for args, parts in cases:
        result = refused(app, args, *parts)
        assert type(result.error) is RoleAppError, args
        # a refused command line does not reach the log either
        assert result.stderr == "" and result.stdout == "", args
    assert journal.events == []

    empty = ModuleDef()
    empty.make(int).using().value(1)
    refused(RoleAppMain(empty), [":x"], "unknown roles: x\n\nthe application declares no roles")
    refused(
        RoleAppMain(empty),
        [],
        "no roles selected to launch",
        "the application declares no roles",
    )


def test_the_error_of_a_refused_command_line_keeps_its_cause() -> None:
    module = ModuleDef()
    SYNC.task(module, Journal(), "known")
    app = RoleAppMain(module)

    duplicated = launch(app, ":known", ":known").raised(RoleAppError)
    assert isinstance(duplicated.__cause__, cli.DuplicatedRolesError)
    usage = launch(app, ":known", "--nope").raised(RoleAppError)
    assert isinstance(usage.__cause__, cli.UsageError)


# Upstream "reject roles whose ids clash, failing early in the launcher lifecycle".
def test_two_components_under_one_role_id_fail_every_launch() -> None:
    journal = Journal()
    module = ModuleDef()
    declare_task(module, SyncTask(journal, "a", None), "clashing")
    clashing = RoleTag(descriptor("clashing"), RoleKind.SERVICE)
    module.make(RoleService).named("b").annotated(clashing).using().value(
        SyncService(journal, "b", None, None)
    )
    SYNC.task(module, journal, "fine")

    result = refused(
        RoleAppMain(module),
        [":fine"],
        'role name clash: "clashing" is declared by RoleTask@clashing at roles/support.py:',
        "and by RoleService@b at roles/test_launch.py:",
        "every role needs a name of its own",
    )

    assert isinstance(result.error, DefinitionError)
    assert journal.events == []


def test_one_component_bound_under_several_conditions_is_one_role() -> None:
    journal = Journal()
    module = ModuleDef()
    declare_task(module, SyncTask(journal, "prod", None), "variants", tags=[Repo.Prod])
    declare_task(module, SyncTask(journal, "dummy", None), "variants", tags=[Repo.Dummy])

    must_launch(RoleAppMain(module), "-u", "repo:dummy", ":variants")

    assert journal.events == ["task dummy()"]


def test_a_binding_that_is_marked_as_a_role_twice_fails_every_launch() -> None:
    journal = Journal()
    module = ModuleDef()
    SYNC.task(module, journal, "fine")
    twice = (RoleTag(descriptor("one"), RoleKind.TASK), RoleTag(descriptor("two"), RoleKind.TASK))
    module.make(RoleTask).named("x").annotated(*twice).using().value(SyncTask(journal, "x", None))

    result = refused(
        RoleAppMain(module),
        [":fine"],
        "the binding of RoleTask@x at roles/test_launch.py:",
        "is marked as a role 2 times",
    )

    assert isinstance(result.error, DefinitionError)
    assert journal.events == []


# ---- declaring roles ----


def test_a_descriptor_that_the_command_line_could_not_name_is_refused() -> None:
    cases = {
        "": "a role needs a name: the id of its descriptor is empty",
        ":colon": 'the role name ":colon" must not start with a colon or contain a space',
        "two words": 'the role name "two words" must not start with a colon or contain a space',
        "tab\tbed": 'the role name "tab\\tbed" must not start with a colon or contain a space',
    }
    for id, problem in cases.items():
        line = here(2)
        with pytest.raises(DefinitionError) as raised:
            RoleDescriptor(id)
        assert raised.value.problems == (problem,)
        assert str(raised.value) == f"roles/test_launch.py:{line}: {problem}"


def test_make_role_binds_the_class_to_its_constructor_and_marks_the_binding() -> None:
    journal = Journal()

    class Report(RoleTask):
        descriptor = RoleDescriptor("report", doc="print the report", free_args=True)

        def __init__(self, source: str) -> None:
            self.source = source

        def start(self, args: cli.EntrypointArgs) -> None:
            journal.add(f"report from {self.source}: {describe_free(args)}")

    class Serve(RoleService):
        descriptor = RoleDescriptor("serve")

        @typing.override
        async def start(self, args: cli.EntrypointArgs) -> None:
            journal.add("serve")

    module = RoleModuleDef()
    line = here(1)
    module.make_role(Report)
    module.make_role(Serve)
    module.make(str).using().value("the ledger")

    report, serve, _ = module.freeze().bindings
    assert report.annotations == (RoleTag(Report.descriptor, RoleKind.TASK),)
    assert serve.annotations == (RoleTag.of(Serve),)
    assert RoleTag.of(Serve).kind is RoleKind.SERVICE
    # the position of a role is where the application declares it, not a line of the library
    assert str(report.origin) == f"roles/test_launch.py:{line}"
    assert str(report.key) == "Report"

    must_launch(RoleAppMain(module), ":serve", ":report", "a", "b")
    assert journal.events == ["report from the ledger: a b", "serve"]


def describe_free(args: cli.EntrypointArgs) -> str:
    return " ".join(args.free_args)


def test_what_is_not_one_kind_of_role_with_a_descriptor_cannot_be_declared() -> None:
    class Both(RoleTask, RoleService):
        descriptor = RoleDescriptor("both")

        def start(self, args: cli.EntrypointArgs) -> None:
            pass

    class Nameless(RoleTask):
        def start(self, args: cli.EntrypointArgs) -> None:
            pass

    class Misnamed(RoleTask):
        descriptor = untyped("misnamed")

        def start(self, args: cli.EntrypointArgs) -> None:
            pass

    class Plain:
        descriptor = RoleDescriptor("plain")

    cases = [
        (Both, "Both is both a RoleTask and a RoleService: a role is a subclass of exactly one"),
        (Plain, "Plain is no role: a role is a subclass of exactly one of RoleTask and"),
        (Nameless, "the role test_what_is_not_one_kind_of_role_with_a_descriptor_cannot_be_"),
        (Misnamed, "Misnamed has no descriptor: give the class the attribute `descriptor = "),
        (object(), "is no role: a role is a subclass"),
    ]
    for candidate, problem in cases:
        module = RoleModuleDef()
        with pytest.raises(DefinitionError) as by_dsl:
            module.make_role(untyped(candidate))
        assert problem in str(by_dsl.value)
        assert str(by_dsl.value).startswith("roles/test_launch.py:")
        # nothing was started: the module has no unfinished definition
        assert module.freeze() == Module.empty()
        with pytest.raises(DefinitionError) as by_tag:
            RoleTag.of(untyped(candidate))
        assert by_tag.value.problems == by_dsl.value.problems


# ---- activation ----


def activation_app(journal: Journal, default: Activation | None = None) -> RoleAppMain:
    module = ModuleDef()
    module.make(str).named("repo").tagged(Repo.Prod).using().value("postgres")
    module.make(str).named("repo").tagged(Repo.Dummy).using().value("memory")
    module.make(str).named("world").tagged(World.Real).using().value("internet")
    module.make(str).named("world").tagged(World.Mock).using().value("fake")

    def show(repo: str, world: str) -> RoleTask:
        return SyncTask(journal, "show", lambda _: journal.add(f"{repo}+{world}"))

    made = Functoid.of(show).annotate_arg("repo", "repo").annotate_arg("world", "world")
    tag = RoleTag(RoleDescriptor("show"), RoleKind.TASK)
    module.make(RoleTask).named("show").annotated(tag).using().functoid(made)
    SYNC.task(module, journal, "plain")
    return RoleAppMain(module, default_activation=default)


# Upstream "override config activations from command-line".
def test_a_choice_of_the_command_line_selects_the_binding_and_replaces_the_default() -> None:
    journal = Journal()
    must_launch(activation_app(journal), "-u", "repo:dummy", "--use=world:mock", ":show")
    assert journal.events == ["task show()", "memory+fake"]

    journal = Journal()
    app = activation_app(journal, Activation(Repo.Prod, World.Real))
    must_launch(app, ":show")
    must_launch(app, "-u", "world:mock", ":show")
    # the same choice twice is one choice
    must_launch(app, "-u", "repo:dummy", "-u", "repo:dummy", ":show")
    # axes and choices are compared in lower case
    must_launch(app, "-u", "Repo:DUMMY", "-u", "WORLD:Mock", ":show")
    assert journal.events == [
        "task show()",
        "postgres+internet",
        "task show()",
        "postgres+fake",
        "task show()",
        "memory+internet",
        "task show()",
        "memory+fake",
    ]


def test_a_choice_that_cannot_be_understood_is_refused() -> None:
    journal = Journal()
    app = activation_app(journal)
    cases: list[tuple[list[str], str]] = [
        (
            ["-u", "repo", ":show"],
            'invalid axis choice "repo": the syntax is axisName:axisChoice, as in repo:prod',
        ),
        (["-u", "repo:", ":show"], 'invalid axis choice "repo:"'),
        # ":prod" starts a role
        (["-u", ":prod", ":show"], "the option -u, --use needs a value"),
        (
            ["-u", "mode:test", ":show"],
            'unknown axis "mode"; the application has repo:(prod|dummy) world:(real|mock)',
        ),
        (
            ["-u", "repo:staging", ":show"],
            'unknown choice "staging" of the axis "repo" (choices: prod, dummy)',
        ),
        (
            ["-u", "repo:prod", "-u", "world:mock", "-u", "repo:dummy", ":show"],
            "conflicting choices, one choice can be activated on each axis: repo: prod, dummy",
        ),
    ]
    for args, part in cases:
        assert type(refused(app, args, part).error) is RoleAppError, args
    assert journal.events == []

    module = ModuleDef()
    SYNC.task(module, journal, "t")
    refused(
        RoleAppMain(module),
        ["-u", "repo:prod", ":t"],
        'unknown axis "repo": the application has no axes',
    )


def region_app(journal: Journal) -> RoleAppMain:
    module = ModuleDef()
    module.make(str).named("region").tagged(Region.EuWest).using().value("eu")
    module.make(str).named("region").tagged(Region.UsEast).using().value("us")

    def show(region: str) -> RoleTask:
        return SyncTask(journal, region, None)

    tag = RoleTag(RoleDescriptor("show"), RoleKind.TASK)
    module.make(RoleTask).named("show").annotated(tag).using().functoid(
        Functoid.of(show).annotate_arg("region", "region")
    )
    return RoleAppMain(module)


def test_axes_and_choices_in_mixed_case_are_matched_whatever_the_case_on_either_side() -> None:
    journal = Journal()
    app = region_app(journal)

    for choice in ("dataregion:euwest", "DATAREGION:EUWEST", "DataRegion:EuWest"):
        must_launch(app, "-u", choice, ":show")
    must_launch(app, "-u", "dataRegion:useast", ":show")

    assert journal.events == ["task eu()", "task eu()", "task eu()", "task us()"]
    refused(
        app,
        ["-u", "dataregion:euwest", "-u", "DataRegion:USEAST", ":show"],
        "conflicting choices, one choice can be activated on each axis: DataRegion: EuWest, UsEast",
    )
    refused(
        app,
        ["-u", "dataregion:apsouth", ":show"],
        'unknown choice "apsouth" of the axis "DataRegion" (choices: EuWest, UsEast)',
    )
    refused(app, ["-u", "region:euwest", ":show"], 'unknown axis "region"; the application has')


def test_two_choices_that_differ_only_in_case_cannot_be_chosen_from_the_command_line() -> None:
    class Shade(Axis):
        Dark = enum.auto()
        Light = enum.auto()

        @property
        def choice_name(self) -> str:
            return "GREY" if self is Shade.Dark else "grey"

    journal = Journal()
    module = ModuleDef()
    SYNC.task(module, journal, "t")
    module.make(int).tagged(Shade.Dark).using().value(1)

    refused(
        RoleAppMain(module),
        ["-u", "shade:grey", ":t"],
        'ambiguous choice "grey" of the axis "shade": 2 of its choices have that name',
    )
    assert journal.events == []


def test_two_axes_that_differ_only_in_case_cannot_be_chosen_from_the_command_line() -> None:
    class Shouting(Axis):
        Loud = enum.auto()

        @classmethod
        def axis_name(cls) -> str:
            return "REPO"

    journal = Journal()
    module = ModuleDef()
    SYNC.task(module, journal, "t")
    module.make(int).tagged(Repo.Prod).using().value(1)
    module.make(str).tagged(Shouting.Loud).using().value("x")

    refused(RoleAppMain(module), ["-u", "repo:prod", ":t"], 'ambiguous axis "repo": 2 axes')
    assert journal.events == []


def test_planning_decides_whether_an_open_axis_matters() -> None:
    journal = Journal()
    app = activation_app(journal)

    result = refused(app, ["-u", "repo:prod", ":show"], "str@world")
    assert isinstance(result.error, PlanningError)
    assert journal.events == []

    # a role that does not depend on the open axes runs, and the launcher says what is open
    result = must_launch(app, "-u", "repo:prod", ":plain")
    assert (
        "WARNING izumi.distage.roles: Some axes have no choice, neither on the command line "
        "nor by default axes=world:(real|mock)\n" in result.stderr
    )
    assert journal.events == ["task plain()"]
    complete = must_launch(app, "-u", "repo:prod", "-u", "world:real", ":plain")
    assert "Some axes have no choice" not in complete.stderr


# ---- what the launcher provides ----


# Upstream "roles do have access to selected components from MainAppModule".
def test_a_role_receives_what_the_launcher_provides() -> None:
    journal = Journal()
    tenant = cli.arg("tenant", "the tenant to serve", "<name>", short="t")
    seen: list[tuple[object, ...]] = []

    def inspecting(
        args: cli.RoleAppArgs,
        info: RolesInfo,
        activation: ActivationInfo,
        app: AppInfo,
        out: RoleOutput,
        shutdown: ShutdownInitiator,
        schema: cli.ParserSchema,
    ) -> RoleTask:
        seen.append((args, info, activation, app, out, shutdown, schema))
        return SyncTask(journal, "inspect", lambda _: print("printed by the role", file=out.stream))

    module = ModuleDef()
    tag = RoleTag(descriptor("inspect"), RoleKind.TASK)
    module.make(RoleTask).named("inspect").annotated(tag).using().func(inspecting)
    SYNC.service(module, journal, "svc")
    module.make(int).tagged(Repo.Prod).using().value(1)
    application = RoleAppMain(
        module,
        name="shop",
        version="7",
        options=cli.ParserDef(tenant),
        required_roles=[cli.RoleArgs("svc", cli.EntrypointArgs.EMPTY)],
    )

    result = must_launch(application, "--tenant=acme", ":inspect", "a", "-f")

    ((args, info, activation, app, out, shutdown, schema),) = seen
    assert result.stdout == "printed by the role\n"
    assert isinstance(out, RoleOutput) and out.colors is False
    assert isinstance(args, cli.RoleAppArgs)
    assert args.global_parameters.find_value(tenant) == cli.RawValue("tenant", "acme")
    # the parsed command line, with the required roles
    assert [role.role for role in args.roles] == ["inspect", "svc"]
    assert args.roles[0].role_parameters.free_args == ("a",)
    assert app == AppInfo("shop", "7")
    assert str(activation) == "repo:(prod|dummy)"
    assert activation == ActivationInfo((Repo,))
    assert isinstance(shutdown, ShutdownInitiator)
    assert isinstance(info, RolesInfo)
    summary = [f"{role.descriptor.id}:{role.kind}" for role in info.available]
    assert summary == ["inspect:task", "svc:service"]
    assert [role.descriptor.id for role in info.required] == ["inspect", "svc"]
    lines = str(info).split("\n")
    assert lines[0].startswith(
        "[+] inspect, task RoleTask@inspect, defined at roles/test_launch.py:"
    )
    assert lines[1].startswith("[+] svc, service RoleService@svc, defined at roles/support.py:")
    assert len(lines) == 2
    assert isinstance(schema, cli.ParserSchema)
    assert [role.id for role in schema.descriptors] == ["inspect", "svc"]
    assert schema.global_args_schema.parser.find("tenant") is tenant


def test_a_binding_of_the_application_replaces_what_the_launcher_provides() -> None:
    seen: list[AppInfo] = []

    def inspecting(app: AppInfo) -> RoleTask:
        seen.append(app)
        return SyncTask(Journal(), "inspect", None)

    module = ModuleDef()
    tag = RoleTag(descriptor("inspect"), RoleKind.TASK)
    module.make(RoleTask).named("inspect").annotated(tag).using().func(inspecting)
    module.make(AppInfo).using().value(AppInfo("renamed", None))

    must_launch(RoleAppMain(module, name="shop"), ":inspect")

    assert seen == [AppInfo("renamed", None)]


def test_an_option_of_the_application_with_a_name_of_the_launcher_is_refused_at_once() -> None:
    for clashing in (cli.flag("u", ""), cli.arg("use", "", ""), cli.flag("x", "", short="ll")):
        with pytest.raises(DefinitionError) as raised:
            RoleAppMain(ModuleDef(), options=cli.ParserDef(clashing))
        name = clashing.long if clashing.short is None else clashing.short
        assert str(raised.value).startswith("roles/test_launch.py:")
        assert raised.value.problems == (
            "the options of the application are declared wrongly: "
            f'the option name "{name}" is declared twice',
        )
        assert isinstance(raised.value.__cause__, cli.ParserDefinitionError)


def test_the_colors_of_the_output_follow_the_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    class Terminal(io.StringIO):
        def isatty(self) -> bool:
            return True

    seen: list[RoleOutput] = []

    def inspecting(out: RoleOutput) -> RoleTask:
        seen.append(out)
        return SyncTask(Journal(), "inspect", None)

    module = ModuleDef()
    tag = RoleTag(descriptor("inspect"), RoleKind.TASK)
    module.make(RoleTask).named("inspect").annotated(tag).using().func(inspecting)
    app = RoleAppMain(module)

    def colors(stream: io.StringIO) -> bool:
        seen.clear()
        app.run([":inspect"], stdout=stream, stderr=io.StringIO())
        (out,) = seen
        assert out.stream is stream
        return out.colors

    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    assert colors(Terminal()) is True
    assert colors(io.StringIO()) is False
    monkeypatch.setenv("NO_COLOR", "1")
    assert colors(Terminal()) is False
    monkeypatch.setenv("NO_COLOR", "")
    assert colors(Terminal()) is True
    monkeypatch.setenv("TERM", "dumb")
    assert colors(Terminal()) is False
    monkeypatch.delenv("TERM")
    assert colors(Terminal()) is True


# ---- origins ----


def test_the_position_of_a_role_is_where_it_was_declared() -> None:
    journal = Journal()
    module = ModuleDef()
    SYNC.task(module, journal, "helper")  # declared inside the helper: that is its position
    line = here(2)
    tag = RoleTag(descriptor("direct"), RoleKind.SERVICE)
    module.make(RoleService).annotated(tag).using().value(SyncService(journal, "d", None, None))
    module.include(BUNDLED_ROLES)

    helper, direct, *bundled = module.freeze().bindings

    assert str(direct.origin) == f"roles/test_launch.py:{line}"
    assert str(helper.origin).startswith("roles/support.py:")
    assert len(bundled) == 3
    for binding in bundled:
        assert binding.origin.file.endswith("izumi/distage/roles/bundled.py"), binding


# ---- overriding ----


def test_a_role_is_replaced_as_any_binding_is() -> None:
    journal = Journal()
    base = ModuleDef()
    SYNC.task(base, journal, "t")
    SYNC.service(base, journal, "s")

    # declared as a role again, it stays one
    fake = ModuleDef()
    declare_task(fake, SyncTask(journal, "fake", None), "t")
    must_launch(RoleAppMain(base.freeze().overridden_by(fake)), ":t")
    assert journal.events == ["task fake()"]

    # replaced by a plain binding, the component is no longer a role
    plain = ModuleDef()
    plain.make(RoleTask).named("t").using().value(SyncTask(journal, "fake", None))
    refused(
        RoleAppMain(base.freeze().overridden_by(plain)),
        [":t"],
        "unknown roles: t",
        "[ ] s, service",
    )


def test_an_application_is_a_value_that_runs_again_and_at_the_same_time() -> None:
    guard = threading.Lock()
    count: dict[str, int] = {}

    def counting(args: cli.RoleAppArgs) -> RoleTask:
        def work(own: cli.EntrypointArgs) -> None:
            with guard:
                label = f"{''.join(own.free_args)}/{len(args.roles)}"
                count[label] = count.get(label, 0) + 1

        return SyncTask(Journal(), "c", work)

    module = ModuleDef()
    tag = RoleTag(descriptor("c"), RoleKind.TASK)
    module.make(RoleTask).named("c").annotated(tag).using().func(counting)
    app = RoleAppMain(module)
    root = logging.getLogger()
    before = (tuple(root.handlers), root.level)
    failures: list[BaseException] = []

    def one(number: int) -> None:
        try:
            app.run([":c", str(number % 4)], stdout=io.StringIO(), stderr=io.StringIO())
        except BaseException as failure:
            failures.append(failure)

    threads = [threading.Thread(target=one, args=(number,)) for number in range(16)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert failures == []
    assert count == {"0/1": 4, "1/1": 4, "2/1": 4, "3/1": 4}
    # launches that overlap leave the root logger as the first of them found it
    assert (tuple(root.handlers), root.level) == before
    assert app == RoleAppMain(module)
