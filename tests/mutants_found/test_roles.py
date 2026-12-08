"""Tests that mutants of the roles asked for (see tools/mutate)."""

from izumi.distage.roles import BUNDLED_ROLES, RoleAppError, RoleAppMain, RoleModuleDef
from tests.roles.support import Journal, Repo, SyncTask, declare_task, must_launch, refused


def test_all_tasks_runs_a_task_under_whichever_of_its_conditions_holds() -> None:
    journal = Journal()
    module = RoleModuleDef()
    module.include(BUNDLED_ROLES)
    declare_task(module, SyncTask(journal, "prod", None), "variants", tags=[Repo.Prod])
    declare_task(module, SyncTask(journal, "dummy", None), "variants", tags=[Repo.Dummy])
    app = RoleAppMain(module)

    must_launch(app, "-u", "repo:dummy", ":all-tasks")
    assert journal.events == ["task dummy()"]

    journal.reset()
    must_launch(app, "-u", "repo:prod", ":all-tasks")
    assert journal.events == ["task prod()"]


def test_a_choice_without_an_axis_is_refused_for_its_syntax() -> None:
    journal = Journal()
    module = RoleModuleDef()
    declare_task(module, SyncTask(journal, "only", None), "only", tags=[Repo.Prod])

    result = refused(RoleAppMain(module), ["--use=:prod", ":only"], 'invalid axis choice ":prod"')

    assert isinstance(result.error, RoleAppError)
    assert journal.events == []
