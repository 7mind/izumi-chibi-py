"""
The shop as a role application: one program with several entrypoints, of which every launch runs
those that its command line names::

    python -m examples.shop :help
    python -m examples.shop :seed alice:100 bob:200              place two orders and end
    python -m examples.shop :api --listen=127.0.0.1:8080         serve orders until interrupted
    python -m examples.shop -u repo:prod :seed alice:100 :api    seed, then serve from one repository
    python -m examples.shop -u world:real --payments-url=http://127.0.0.1:9000 :health
"""

import logging
import threading
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer

from examples.shop.module import App, Repo, Scene, Server, World
from examples.shop.shop import (
    FixedClock,
    HealthCheck,
    Order,
    OrderExistsError,
    OrderService,
    Request,
    health_report,
    run_checks,
)
from izumi.distage import Activation, cli
from izumi.distage.roles import (
    BUNDLED_ROLES,
    RoleAppMain,
    RoleDescriptor,
    RoleModuleDef,
    RoleOutput,
    RoleService,
    RoleTask,
    Stop,
)

# ---- options of the application ----

DATA_DIR_OPTION = cli.arg(
    "data-dir", "the data directory, with -u scene:provided", "<dir>", short="d"
)
PAYMENTS_OPTION = cli.arg(
    "payments-url", "the payment service, with -u world:real", "<url>", short="p"
)


def option(definition: cli.ArgDef) -> Callable[[cli.RoleAppArgs], str]:
    """Make a component of an option of the application: its value on the command line."""

    def value(args: cli.RoleAppArgs) -> str:
        given = args.global_parameters.find_value(definition)
        if given is None:
            raise LookupError(f"this assembly needs the option --{definition.long}")
        return given.value

    return value


# ---- the role :api ----

LISTEN_OPTION = cli.arg(
    "listen", "the address to listen on (127.0.0.1:8080 by default)", "<host:port>", short="l"
)
DEFAULT_ADDRESS = "127.0.0.1:8080"


class Api(RoleService):
    """Serves orders over HTTP."""

    descriptor = RoleDescriptor(
        "api",
        doc="serve orders over HTTP until the application is stopped",
        notes=(
            "POST /orders with id, customer and amount places an order; "
            "GET /health reports the health checks"
        ),
        options=cli.ParserDef(LISTEN_OPTION),
    )

    def __init__(self, server: Server, output: RoleOutput, log: logging.Logger) -> None:
        self._server = server
        self._output = output
        self._log = log
        self._requests = 0

    def start(self, args: cli.EntrypointArgs) -> Stop:
        """Listen, and serve in a thread. What is returned stops serving and waits for the thread."""
        given = args.find_value(LISTEN_OPTION)
        host, _, port = (DEFAULT_ADDRESS if given is None else given.value).rpartition(":")
        http_server = HTTPServer((host, int(port)), self._handler())
        serving = threading.Thread(target=http_server.serve_forever)
        serving.start()
        # the address is what the role was asked for, so it goes to the output and not to the log
        address = f"http://{host}:{http_server.server_port}"
        print(f"listening on {address}", file=self._output.stream, flush=True)

        def stop() -> None:
            http_server.shutdown()
            serving.join()
            http_server.server_close()
            self._log.info("the API stopped after %d requests to place an order", self._requests)

        return stop

    def _place(self, form: dict[str, list[str]]) -> tuple[HTTPStatus, str]:
        try:
            order = Order(form["id"][0], form["customer"][0], int(form["amount"][0]))
        except (KeyError, ValueError):
            return HTTPStatus.BAD_REQUEST, "an order needs id, customer and amount\n"
        self._requests += 1
        try:
            receipt = self._server.handle(Request(f"req-{self._requests}", order))
        except OrderExistsError as refused:
            return HTTPStatus.CONFLICT, f"{refused}\n"
        return HTTPStatus.OK, f"{receipt}\n"

    def _health(self) -> tuple[HTTPStatus, str]:
        results = self._server.health()
        healthy = all(failure is None for failure in results.values())
        status = HTTPStatus.OK if healthy else HTTPStatus.SERVICE_UNAVAILABLE
        return status, health_report(results)

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                if self.path != "/orders":
                    self._answer(HTTPStatus.NOT_FOUND, "POST /orders places an order\n")
                    return
                length = int(self.headers.get("Content-Length", "0"))
                form = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8"))
                self._answer(*api._place(form))

            def do_GET(self) -> None:
                if self.path != "/health":
                    self._answer(HTTPStatus.NOT_FOUND, "GET /health reports the health checks\n")
                    return
                self._answer(*api._health())

            def _answer(self, status: HTTPStatus, text: str) -> None:
                body = text.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                api._log.debug(format, *args)

        return Handler


# ---- the role :seed ----

PREFIX_OPTION = cli.arg(
    "prefix", 'the prefix of the order identifiers ("seed" by default)', "<text>", short="p"
)


class Seed(RoleTask):
    """Places the orders that its arguments describe. It needs the order service and nothing of
    the API."""

    descriptor = RoleDescriptor(
        "seed",
        doc="place the orders given as customer:amount",
        options=cli.ParserDef(PREFIX_OPTION),
        free_args=True,
    )

    def __init__(self, service: OrderService, output: RoleOutput) -> None:
        self._service = service
        self._output = output

    def start(self, args: cli.EntrypointArgs) -> None:
        given = args.find_value(PREFIX_OPTION)
        prefix = "seed" if given is None else given.value
        for number, text in enumerate(args.free_args, start=1):
            customer, _, amount = text.partition(":")
            if customer == "" or not amount.isdecimal():
                raise ValueError(f"{text} is not an order: customer:amount expected")
            receipt = self._service.place(Order(f"{prefix}-{number}", customer, int(amount)))
            print(receipt, file=self._output.stream)


# ---- the role :health ----


class Health(RoleTask):
    """Runs the health checks once."""

    descriptor = RoleDescriptor(
        "health", doc="run the health checks of this assembly once and fail if one fails"
    )

    def __init__(self, checks: set[HealthCheck], output: RoleOutput) -> None:
        self._checks = checks
        self._output = output

    def start(self, args: cli.EntrypointArgs) -> None:
        del args  # the role takes none, and the launcher refuses any
        results = run_checks(self._checks)
        print(health_report(results), end="", file=self._output.stream)
        if any(failure is not None for failure in results.values()):
            raise RuntimeError("the application is not healthy")


# ---- the application ----


class Roles(RoleModuleDef):
    """The roles of the shop and what they read from the command line."""

    def __init__(self) -> None:
        super().__init__()
        self.make_role(Api)
        self.make_role(Seed)
        self.make_role(Health)

        # the settings of the application are options of its command line
        self.make(str).named("data-dir").using().func(option(DATA_DIR_OPTION))
        self.make(str).named("payments-url").using().func(option(PAYMENTS_OPTION))
        # the mocked world has a clock that stands still
        self.make(FixedClock).using().value(FixedClock(datetime(2026, 12, 6, 12, tzinfo=UTC)))


# The shop as a role application. Without -u it keeps orders in memory, records payments instead
# of making them, and would look after its data directory itself.
LAUNCHER = RoleAppMain(
    App(),
    Roles(),
    BUNDLED_ROLES,  # :help, :all-tasks, :all-roles
    name="shop",
    version="example",
    options=cli.ParserDef(DATA_DIR_OPTION, PAYMENTS_OPTION),
    default_activation=Activation(Repo.Dummy, World.Mock, Scene.Managed),
)
