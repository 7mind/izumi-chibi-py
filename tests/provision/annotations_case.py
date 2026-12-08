"""
An application whose annotations are strings: the module is compiled with
``from __future__ import annotations``, and classes are used before they are defined.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Annotated, Optional

from izumi.distage import Factory, Id, Lifecycle, ModuleDef, Subcontext


class App:
    def __init__(
        self,
        service: Service,
        url: Annotated[str, Id("url")],
        plugins: set[Plugin],
        sessions: Factory[Session],
        requests: Subcontext[Handler],
        log: logging.Logger,
        cache: Cache | None,
        metrics: Optional[Metrics] = None,  # noqa: UP045 - the old spelling is the subject
        *,
        retries: Annotated[int, Id("retries")] = 3,
    ) -> None:
        self.service = service
        self.url = url
        self.plugins = plugins
        self.sessions = sessions
        self.requests = requests
        self.log = log
        self.cache = cache
        self.metrics = metrics
        self.retries = retries


class Service:
    def __init__(self, connection: Connection, /) -> None:
        self.connection = connection


class Connection:
    def __init__(self, url: str) -> None:
        self.url = url
        self.open = True


class Plugin:
    def __init__(self, service: Service) -> None:
        self.service = service


class Session:
    def __init__(self, service: Service, user: str) -> None:
        self.service = service
        self.user = user


class Handler:
    def __init__(self, service: Service, request: Request) -> None:
        self.service = service
        self.request = request


class Request:
    def __init__(self, path: str) -> None:
        self.path = path


class Cache:
    pass


class Metrics:
    pass


def connect(url: Annotated[str, Id("url")]) -> Iterator[Connection]:
    connection = Connection(url)
    yield connection
    connection.open = False


def describe(app: App, connection: Connection, cache: Cache | None = None) -> str:
    return f"{app.url} {connection.url} {cache}"


def app_module() -> ModuleDef:
    handling = ModuleDef()
    handling.make(Handler).using().type(Handler)
    module = ModuleDef()
    module.make(App).using().type(App)
    module.make(Service).using().type(Service)
    module.make(str).named("url").using().value("db://x")
    module.make(Connection).using().from_resource(Lifecycle.from_generator(connect))
    module.many(Plugin).add_type(Plugin)
    module.make(Factory[Session]).using().factory_type(Session)
    module.make_subcontext(Handler).with_submodule(handling).local_dependency(Request)
    return module
