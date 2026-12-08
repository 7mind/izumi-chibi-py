"""
The idea of distage in one file: an application that can be assembled in two ways, a check of
both, and a run of each.
"""

import enum
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from izumi.distage import Activation, Axis, Injector, Lifecycle, ModuleDef, PlannerInput, Roots

# The application. Its classes and functions do not refer to the library.


class Repository(Protocol):
    def describe(self) -> str: ...


@dataclass(frozen=True)
class Config:
    dsn: str


@dataclass(frozen=True)
class Postgres:
    dsn: str

    def describe(self) -> str:
        return f"postgres at {self.dsn}"


class InMemory:
    def describe(self) -> str:
        return "memory"


def connect(config: Config) -> Iterator[Postgres]:
    """Give the repository, and take it back when it is no longer used."""
    print("connect to", config.dsn)
    yield Postgres(config.dsn)
    print("disconnect from", config.dsn)


class Service:
    def __init__(self, repo: Repository) -> None:
        self.repo = repo

    def serve(self) -> None:
        print("serving from", self.repo.describe())


# The ways to assemble it: one axis with two choices, and a binding of the repository for each.


class Repo(Axis):
    Prod = enum.auto()
    Dummy = enum.auto()


app = ModuleDef()
app.make(Repository).tagged(Repo.Prod).using().from_resource(Lifecycle.from_generator(connect))
app.make(Repository).tagged(Repo.Dummy).using().type(InMemory)
app.make(Service).using().type(Service)


def serve(service: Service) -> None:
    service.serve()


def main() -> None:
    injector = Injector()
    service = Roots.target(Service)

    # The module has a mistake that shows only in production: nothing binds Config. Verification
    # finds it without connecting to anything.
    print(injector.verify(PlannerInput([app], service)))

    settings = ModuleDef()
    settings.make(Config).using().value(Config(dsn="postgres://shop"))
    print(injector.verify(PlannerInput([app, settings], service)))

    # produce_run plans the roots and what the function needs, constructs it, calls the function
    # and releases everything. The in-memory assembly never touches Config or Postgres.
    for repo in (Repo.Dummy, Repo.Prod):
        injector.produce_run(PlannerInput([app, settings], service, Activation(repo)), serve)


if __name__ == "__main__":
    main()
