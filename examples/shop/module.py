"""How the shop is assembled: its axes, its modules and its root."""

import enum

from examples.shop.shop import (
    Clock,
    DataDir,
    FileRepository,
    FixedClock,
    HealthCheck,
    HttpGateway,
    MemoryRepository,
    OrderHandler,
    OrderRepository,
    OrderService,
    PaymentGateway,
    Receipt,
    ReceiptPrinter,
    RecordingGateway,
    Request,
    RequestLog,
    SystemClock,
    audited,
    data_dir_check,
    existing_data_dir,
    make_receipt,
    payments_check,
    repository_check,
    temp_data_dir,
)
from izumi.distage import (
    Axis,
    DIKey,
    Factory,
    Functoid,
    Lifecycle,
    ModuleDef,
    StandardAxis,
    Subcontext,
)

# The axes of the application. Two of them are the standard ones; the third is its own.
Repo = StandardAxis.Repo
World = StandardAxis.World


class Scene(Axis):
    """Who looks after the data directory: the application, or its surroundings."""

    Managed = enum.auto()
    Provided = enum.auto()


# The values that the surroundings of the application supply. Which of them are needed depends on
# the activation.
PAYMENTS_URL = DIKey.of(str, "payments-url")  # world:real
DATA_DIR = DIKey.of(str, "data-dir")  # repo:prod with scene:provided
SETTINGS: tuple[DIKey[object], ...] = (PAYMENTS_URL, DATA_DIR, DIKey.of(FixedClock))  # world:mock


class Server:
    """The root of the application: it handles requests and reports health."""

    def __init__(self, handlers: Subcontext[OrderHandler], checks: set[HealthCheck]) -> None:
        self._handlers = handlers
        self._checks = checks

    def handle(self, request: Request) -> Receipt:
        """Place the order of a request. Everything that belongs to the request is made for it
        and released when it is done."""
        with self._handlers.provide(Request, request).produce() as handler:
            return handler.handle()

    def health(self) -> dict[str, Exception | None]:
        """Run the health checks that this assembly of the application has."""
        results: dict[str, Exception | None] = {}
        for check in sorted(self._checks, key=lambda check: check.name):
            try:
                check.check()
            except Exception as failure:
                results[check.name] = failure
            else:
                results[check.name] = None
        return results


class Storage(ModuleDef):
    """The repository of orders."""

    def __init__(self) -> None:
        super().__init__()
        self.make(OrderRepository).tagged(Repo.Dummy).using().type(MemoryRepository)
        self.make(OrderRepository).tagged(Repo.Prod).using().type(FileRepository)

        # The file repository needs a directory. Either the application looks after one itself,
        # or it is told where one is. Under repo:dummy nobody asks for a directory, and neither
        # binding runs.
        self.make(DataDir).tagged(Scene.Managed).using().from_resource(
            Lifecycle.from_generator(temp_data_dir)
        )
        self.make(DataDir).tagged(Scene.Provided).using().functoid(
            Functoid.of(existing_data_dir).annotate_arg("path", "data-dir")
        )


class Payments(ModuleDef):
    """The payment gateway."""

    def __init__(self) -> None:
        super().__init__()
        self.make(HttpGateway).using().functoid(
            Functoid.of(HttpGateway).annotate_arg("url", "payments-url")
        )
        self.make(PaymentGateway).tagged(World.Real).using().ref(HttpGateway)

        self.make(RecordingGateway).using().type(RecordingGateway)
        self.make(PaymentGateway).tagged(World.Mock).using().ref(RecordingGateway)

        # whichever gateway there is, what it charges is logged
        self.modify(PaymentGateway).by(audited)


class Requests(ModuleDef):
    """The module of one request: what is bound here is made anew for every request. The request
    itself is supplied by whoever handles it; the service comes from the application."""

    def __init__(self) -> None:
        super().__init__()
        self.make(RequestLog).using().type(RequestLog)
        self.make(OrderHandler).using().type(OrderHandler)


class App(ModuleDef):
    """The whole application."""

    def __init__(self) -> None:
        super().__init__()
        self.include(Storage())
        self.include(Payments())

        # a default, and a binding that is more specific where the world is mocked
        self.make(Clock).using().type(SystemClock)
        self.make(Clock).tagged(World.Mock).using().ref(FixedClock)

        # make_receipt takes a clock, which is injected, and an order and a payment, which the
        # caller of the factory gives; the service knows the factory as a ReceiptPrinter
        self.make(Factory[Receipt]).using().factory_func(make_receipt)
        self.make(ReceiptPrinter).using().ref(Factory[Receipt])
        self.make(OrderService).using().type(OrderService)

        # which checks there are depends on how the application is assembled
        (
            self.many(HealthCheck)
            .add_func(repository_check)
            .add_func(data_dir_check)
            .tagged(Repo.Prod)
            .add_func(payments_check)
            .tagged(World.Real)
        )

        self.make_subcontext(OrderHandler).with_submodule(Requests()).local_dependency(Request)
        self.make(Server).using().type(Server)
