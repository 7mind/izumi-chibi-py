"""The shop: orders, storage, payments, receipts, health checks and the handling of a request."""

import http.client
import json
import logging
import shutil
import tempfile
import urllib.parse
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

# How long the payment service may take to answer, in seconds.
PAYMENT_TIMEOUT = 5.0


@dataclass(frozen=True)
class Order:
    """What a customer buys."""

    id: str
    customer: str
    amount: int


# ---- storage ----


class OrderRepository(Protocol):
    """Stores orders."""

    def save(self, order: Order) -> None: ...

    def find(self, id: str) -> Order | None: ...


class MemoryRepository:
    """Keeps orders in memory."""

    def __init__(self) -> None:
        self._orders: dict[str, Order] = {}

    def save(self, order: Order) -> None:
        self._orders[order.id] = order

    def find(self, id: str) -> Order | None:
        return self._orders.get(id)


@dataclass(frozen=True)
class DataDir:
    """The directory in which the file repository keeps its orders."""

    path: Path


def temp_data_dir(log: logging.Logger) -> Iterator[DataDir]:
    """Create a directory for the lifetime of the application and remove it afterwards."""
    path = Path(tempfile.mkdtemp(prefix="shop-orders-"))
    log.info("data directory created")
    yield DataDir(path)
    shutil.rmtree(path)
    log.info("data directory removed")


def existing_data_dir(path: str) -> DataDir:
    """Use a directory that somebody else maintains."""
    directory = Path(path)
    if not directory.is_dir():
        raise NotADirectoryError(f"the data directory {path} is not a directory")
    return DataDir(directory)


class FileRepository:
    """Keeps every order in a file of its own."""

    def __init__(self, data_dir: DataDir) -> None:
        self._dir = data_dir.path

    def _path(self, id: str) -> Path:
        return self._dir / f"{urllib.parse.quote(id, safe='')}.json"

    def save(self, order: Order) -> None:
        self._path(order.id).write_text(json.dumps(asdict(order)), encoding="utf-8")

    def find(self, id: str) -> Order | None:
        path = self._path(id)
        if not path.is_file():
            return None
        return Order(**json.loads(path.read_text(encoding="utf-8")))


# ---- payments ----


class PaymentError(Exception):
    """A customer could not be charged."""


class PaymentGateway(Protocol):
    """Charges customers."""

    def charge(self, customer: str, amount: int) -> str:
        """Charge the customer and return the identifier of the payment."""
        ...


class HttpGateway:
    """Charges through a payment service."""

    def __init__(self, url: str) -> None:
        address = urllib.parse.urlsplit(url)
        if address.scheme != "http" or address.hostname is None:
            raise ValueError(f"the address of the payment service is not an http URL: {url}")
        self._host = address.hostname
        self._port = address.port

    def _request(self, method: str, path: str, body: str | None) -> tuple[int, str]:
        connection = http.client.HTTPConnection(self._host, self._port, timeout=PAYMENT_TIMEOUT)
        try:
            headers = {} if body is None else {"Content-Type": "application/x-www-form-urlencoded"}
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            return response.status, response.read().decode("utf-8").strip()
        finally:
            connection.close()

    def charge(self, customer: str, amount: int) -> str:
        form = urllib.parse.urlencode({"customer": customer, "amount": amount})
        status, text = self._request("POST", "/charge", form)
        if status != http.client.OK:
            raise PaymentError(f"the payment service answered {status}: {text}")
        return text

    def ping(self) -> None:
        """Raise unless the payment service answers."""
        status, text = self._request("GET", "/health", None)
        if status != http.client.OK:
            raise PaymentError(f"the payment service answered {status}: {text}")


class RecordingGateway:
    """Charges nobody and remembers what it was asked to charge."""

    def __init__(self) -> None:
        self.charges: list[str] = []

    def charge(self, customer: str, amount: int) -> str:
        self.charges.append(f"{customer}:{amount}")
        return f"recorded-{len(self.charges)}"


class AuditedGateway:
    """Logs every charge of the gateway behind it."""

    def __init__(self, gateway: PaymentGateway, log: logging.Logger) -> None:
        self._gateway = gateway
        self._log = log

    def charge(self, customer: str, amount: int) -> str:
        payment = self._gateway.charge(customer, amount)
        self._log.info("charged %s %d: %s", customer, amount, payment)
        return payment


def audited(gateway: PaymentGateway, log: logging.Logger) -> PaymentGateway:
    """Put an audit log in front of a gateway, whichever it is."""
    return AuditedGateway(gateway, log)


# ---- time ----


class Clock(Protocol):
    """Tells the time."""

    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass(frozen=True)
class FixedClock:
    """Always tells the same time."""

    at: datetime

    def now(self) -> datetime:
        return self.at


# ---- the service ----


@dataclass(frozen=True)
class Receipt:
    """What the customer gets."""

    order: Order
    payment_id: str
    at: datetime

    def __str__(self) -> str:
        order = self.order
        return (
            f"order {order.id} for {order.customer}: {order.amount} paid ({self.payment_id}) "
            f"at {self.at.isoformat()}"
        )


def make_receipt(clock: Clock, order: Order, payment_id: str) -> Receipt:
    """Make a receipt. The clock is a dependency; the order and the payment are known only when a
    receipt is made."""
    return Receipt(order, payment_id, clock.now())


class ReceiptPrinter(Protocol):
    """Makes receipts. distage builds one from `make_receipt`: assisted injection."""

    def create(self, order: Order, payment_id: str) -> Receipt: ...


class OrderExistsError(Exception):
    """An order with that identifier was placed before."""


class OrderService:
    """Takes orders."""

    def __init__(
        self, repository: OrderRepository, gateway: PaymentGateway, receipts: ReceiptPrinter
    ) -> None:
        self._repository = repository
        self._gateway = gateway
        self._receipts = receipts

    def place(self, order: Order) -> Receipt:
        if self._repository.find(order.id) is not None:
            raise OrderExistsError(f"order {order.id} exists already")
        payment_id = self._gateway.charge(order.customer, order.amount)
        self._repository.save(order)
        return self._receipts.create(order, payment_id)


# ---- health ----


@dataclass(frozen=True)
class HealthCheck:
    """Tells whether a part of the application works: `check` raises if it does not."""

    name: str
    check: Callable[[], None]


def repository_check(repository: OrderRepository) -> HealthCheck:
    def check() -> None:
        repository.find("health-check")

    return HealthCheck("repository", check)


def data_dir_check(data_dir: DataDir) -> HealthCheck:
    def check() -> None:
        if not data_dir.path.is_dir():
            raise NotADirectoryError(str(data_dir.path))

    return HealthCheck("data directory", check)


def payments_check(gateway: HttpGateway) -> HealthCheck:
    return HealthCheck("payments", gateway.ping)


def run_checks(checks: set[HealthCheck]) -> dict[str, Exception | None]:
    """Run health checks, sorted by name, and return for each what it raised, if anything."""
    results: dict[str, Exception | None] = {}
    for check in sorted(checks, key=lambda check: check.name):
        try:
            check.check()
        except Exception as failure:
            results[check.name] = failure
        else:
            results[check.name] = None
    return results


def health_report(results: dict[str, Exception | None]) -> str:
    """Render the results of health checks, one per line."""
    return "".join(
        f"{name}: {'ok' if failure is None else failure}\n" for name, failure in results.items()
    )


# ---- requests ----


@dataclass(frozen=True)
class Request:
    """One request to place an order."""

    id: str
    order: Order


class RequestLog:
    """The log of one request: every line names the request."""

    def __init__(self, request: Request, log: logging.Logger) -> None:
        self._request = request
        self._log = log

    def info(self, message: str) -> None:
        self._log.info("request %s: %s", self._request.id, message)


class OrderHandler:
    """Handles one request. A new one is made for every request, with that request and its log;
    the service behind it is shared."""

    def __init__(self, request: Request, log: RequestLog, service: OrderService) -> None:
        self._request = request
        self._log = log
        self._service = service

    def handle(self) -> Receipt:
        order = self._request.order
        try:
            receipt = self._service.place(order)
        except OrderExistsError:
            self._log.info(f"order {order.id} refused")
            raise
        self._log.info(f"order {order.id} placed, payment {receipt.payment_id}")
        return receipt
