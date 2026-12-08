"""
Roles: an application that has several entrypoints, and the launcher that lets every launch
choose which of them to run.

A role is a component that is started from the command line. There are two kinds: a `RoleTask`
does its work and ends, a `RoleService` keeps running until the application is stopped. Roles are
declared in the modules of the application, next to the components they use::

    class Migrate(RoleTask):
        descriptor = RoleDescriptor("migrate", doc="bring the schema to a version", free_args=True)

        def __init__(self, database: Database) -> None:
            self.database = database

        def start(self, args: cli.EntrypointArgs) -> None:
            ...

    module = RoleModuleDef()
    module.make_role(Migrate)
    module.make_role(Api)
    module.include(BUNDLED_ROLES)   # :help, :all-tasks, :all-roles

    app = RoleAppMain(module, name="shop")

    if __name__ == "__main__":
        app.main()                  # shop -u repo:dummy :migrate 42 :api --listen=:8080

The roles named on the command line are the roots of one plan, so the components that several
roles use exist once, and what no selected role needs is not constructed. Tasks run first, in the
order of the command line; then the services are started. When the process receives SIGINT or
SIGTERM, the services are stopped in the reverse order and everything that was acquired is
released.

The command line has the syntax of `izumi.distage.cli`. The options of the launcher are
``-u axis:choice`` (repeatable), which selects a choice on an axis of the application, ``-ll`` for
the level of the log and ``-lf`` for its format. Options that are not declared, by the launcher,
by the application or by a role, are errors.

`RoleAppMain.check` verifies in a test, without starting anything, that every role can be
assembled under every activation.
"""

from izumi.distage.roles.bundled import (
    ALL_ROLES_DESCRIPTOR,
    ALL_TASKS_DESCRIPTOR,
    BUNDLED_ROLES,
    HELP_DESCRIPTOR,
)
from izumi.distage.roles.errors import RoleAppError, RoleAppFailures
from izumi.distage.roles.info import ActivationInfo, AppInfo, RoleBinding, RoleOutput, RolesInfo
from izumi.distage.roles.launcher import RoleAppMain
from izumi.distage.roles.role import (
    RoleDescriptor,
    RoleKind,
    RoleModuleDef,
    RoleService,
    RoleTag,
    RoleTask,
    Stop,
)
from izumi.distage.roles.shutdown import ShutdownInitiator

__all__ = [
    "ALL_ROLES_DESCRIPTOR",
    "ALL_TASKS_DESCRIPTOR",
    "BUNDLED_ROLES",
    "HELP_DESCRIPTOR",
    "ActivationInfo",
    "AppInfo",
    "RoleAppError",
    "RoleAppFailures",
    "RoleAppMain",
    "RoleBinding",
    "RoleDescriptor",
    "RoleKind",
    "RoleModuleDef",
    "RoleOutput",
    "RoleService",
    "RoleTag",
    "RoleTask",
    "RolesInfo",
    "ShutdownInitiator",
    "Stop",
]
