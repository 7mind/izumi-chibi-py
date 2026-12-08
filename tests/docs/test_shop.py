"""
The shop of `examples/shop`, assembled for production, for an integration test and for a unit
test; every assembly verified; and a broken variant found with its counterexample.
"""

from __future__ import annotations

import logging
import threading
import urllib.parse
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from examples.shop.module import DATA_DIR, PAYMENTS_URL, SETTINGS, App, Repo, Scene, Server, World
from examples.shop.shop import (
    DataDir,
    FixedClock,
    HttpGateway,
    Order,
    OrderExistsError,
    OrderRepository,
    RecordingGateway,
    Request,
    temp_data_dir,
)
from izumi.distage import (
    Activation,
    DIKey,
    Injector,
    IssueKind,
    Lifecycle,
    Module,
    ModuleDef,
    PlannerInput,
    PlanningError,
    ProvisioningError,
    Roots,
)

NOON = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
ALICE = Request("req-1", Order("o-1", "alice", 100))
SERVER = Roots.target(Server)


def settings(**named: str) -> ModuleDef:
    """What the surroundings give the application in a test."""
    module = ModuleDef()
    module.make(FixedClock).using().value(FixedClock(NOON))
    for name, value in named.items():
        module.make(str).named(name.replace("_", "-")).using().value(value)
    return module


class Payments(BaseHTTPRequestHandler):
    """A payment service for one test."""

    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        form = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8"))
        self._answer(f"pay-{form['customer'][0]}-{form['amount'][0]}")

    def do_GET(self) -> None:
        self._answer("ok")

    def _answer(self, text: str) -> None:
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        del format, args  # the test is not interested in the access log


@contextmanager
def payment_service() -> Iterator[str]:
    """Run a payment service on a free local port and give its URL."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Payments)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [f"{record.name}: {record.getMessage()}" for record in caplog.records]


def test_the_production_assembly(caplog: pytest.LogCaptureFixture) -> None:
    """
    Orders in files, payments over HTTP, and a data directory that the application creates and
    removes itself.
    """
    caplog.set_level(logging.INFO, logger="examples.shop")
    seen: list[Path] = []

    def use(server: Server, data_dir: DataDir) -> None:
        seen.append(data_dir.path)
        receipt = server.handle(ALICE)
        assert receipt.payment_id == "pay-alice-100"
        # the order is in a file while the application runs
        assert (data_dir.path / "o-1.json").is_file()
        # the same order again is refused, by the service that all requests share
        with pytest.raises(OrderExistsError):
            server.handle(Request("req-2", ALICE.order))
        assert server.health() == {"data directory": None, "payments": None, "repository": None}

    with payment_service() as url:
        activation = Activation(Repo.Prod, World.Real, Scene.Managed)
        module = Module.of(App(), settings(payments_url=url))
        Injector().produce_run(PlannerInput([module], SERVER, activation), use)

    # the application created the directory and removed it when it was done
    assert len(seen) == 1 and not seen[0].exists()
    # the loggers were injected, each named after the function or the class that received it
    assert messages(caplog) == [
        "examples.shop.shop.temp_data_dir: data directory created",
        "examples.shop.shop.audited: charged alice 100: pay-alice-100",
        "examples.shop.shop.RequestLog: request req-1: order o-1 placed, payment pay-alice-100",
        "examples.shop.shop.RequestLog: request req-2: order o-1 refused",
        "examples.shop.shop.temp_data_dir: data directory removed",
    ]


def test_the_integration_assembly(tmp_path: Path) -> None:
    """The real repository against a directory that the test provides, and no payments."""
    activation = Activation(Repo.Prod, World.Mock, Scene.Provided)

    def use(server: Server, payments: RecordingGateway) -> None:
        receipt = server.handle(ALICE)
        assert (receipt.at, receipt.payment_id) == (NOON, "recorded-1")
        assert payments.charges == ["alice:100"]
        assert server.health() == {"data directory": None, "repository": None}

    module = Module.of(App(), settings(data_dir=str(tmp_path)))
    Injector().produce_run(PlannerInput([module], SERVER, activation), use)
    # the directory is not the application's: it stays, with the order in it
    assert (tmp_path / "o-1.json").is_file()

    # a directory that does not exist is refused when the application starts
    missing = Module.of(App(), settings(data_dir=str(tmp_path / "nowhere")))
    with pytest.raises(ProvisioningError) as refused:
        Injector().produce_run(PlannerInput([missing], SERVER, activation), use)
    assert refused.value.key == DIKey.of(DataDir)
    assert isinstance(refused.value.__cause__, NotADirectoryError)


def test_the_unit_assembly() -> None:
    """
    Nothing outside the process. The scene is left open, because without the file repository
    nothing depends on it.
    """
    module = Module.of(App(), settings())
    activation = Activation(Repo.Dummy, World.Mock)
    injector = Injector()

    plan = injector.plan(PlannerInput([module], SERVER, activation))
    # only what this assembly needs is in the plan
    for absent in (DIKey.of(DataDir), DIKey.of(HttpGateway), PAYMENTS_URL, DATA_DIR):
        assert plan.step(absent) is None, f"{absent} is in the plan:\n{plan}"
    with injector.produce(plan) as locator:
        server = locator.get(Server)
        receipt = server.handle(ALICE)
        assert (
            str(receipt)
            == "order o-1 for alice: 100 paid (recorded-1) at 2026-12-06T12:00:00+00:00"
        )
        assert server.health() == {"repository": None}

    # which repository to use cannot be left open: the plan would depend on it
    with pytest.raises(PlanningError) as undecided:
        injector.plan(PlannerInput([module], SERVER, Activation(World.Mock)))
    issue = undecided.value.issues[0]
    assert (issue.kind, issue.key) == (IssueKind.CONFLICTING_BINDINGS, DIKey.of(OrderRepository))


def test_every_assembly_is_valid() -> None:
    """
    The application is valid under every activation, given the settings. This is the test that
    keeps an assembly nobody ran lately from breaking unnoticed.
    """
    report = Injector().verify(PlannerInput([App()], SERVER), provided=SETTINGS)
    assert report.ok, report


def test_a_broken_assembly_is_found_with_a_counterexample() -> None:
    """
    A mistake that shows under one combination of choices only: the application is no longer told
    how to use a directory that is given to it.
    """
    only_managed = ModuleDef()
    only_managed.make(DataDir).tagged(Scene.Managed).using().from_resource(
        Lifecycle.from_generator(temp_data_dir)
    )
    broken = Module.of(App()).overridden_by(only_managed)
    injector = Injector()

    report = injector.verify(PlannerInput([broken], SERVER), provided=SETTINGS)
    assert not report.ok and len(report.failures) == 1 and not report.unused, report
    failure = report.failures[0]
    assert (failure.issue.kind, failure.issue.key) == (IssueKind.MISSING_BINDING, DIKey.of(DataDir))
    assert failure.under == Activation(Repo.Prod, Scene.Provided)
    assert failure.counterexample.choices >= {Repo.Prod, Scene.Provided}
    assert [str(key) for key in failure.issue.path][:1] == ["Server"]
    assert str(failure).startswith("missing binding: DataDir\n    path: Server -> ")

    # planning under the counterexample fails in the way the report says
    settled = Module.of(broken, settings(payments_url="http://127.0.0.1:1", data_dir="."))
    with pytest.raises(PlanningError) as planned:
        injector.plan(PlannerInput([settled], SERVER, failure.counterexample))
    assert [(issue.kind, issue.key) for issue in planned.value.issues] == [
        (IssueKind.MISSING_BINDING, DIKey.of(DataDir))
    ]
    # and the other assemblies are untouched
    assert injector.verify(
        PlannerInput([broken], SERVER), provided=SETTINGS, exclude=[(Repo.Prod, Scene.Provided)]
    ).ok
