"""Tests that mutants of planning and of provisioning asked for (see tools/mutate)."""

import pytest

from izumi.distage import (
    Factory,
    Injector,
    IssueKind,
    ModuleDef,
    PlannerInput,
    PlanningError,
    ProvisioningError,
    Roots,
    StandardAxis,
)
from izumi.distage.plan import Source

Repo = StandardAxis.Repo


class Config:
    def __init__(self, text: str) -> None:
        self.text = text


class Service:
    def __init__(self, config: Config) -> None:
        self.config = config


def test_a_modification_alone_does_not_make_its_key_available_to_a_factory() -> None:
    module = ModuleDef()
    module.modify(Config).by(lambda config: config)
    module.make(Factory[Service]).using().factory_type(Service)

    plan = Injector().plan(PlannerInput.target([module], Factory[Service]))

    (step,) = plan.steps
    assert step.definition is not None
    assert [argument.source for argument in step.definition.arguments] == [Source.ASSISTED]


def test_an_optional_parameter_of_a_consumer_leaves_a_required_root_required() -> None:
    def consumer(config: Config | None) -> Config | None:
        return config

    input = PlannerInput([ModuleDef()], Roots.target(Config))

    with pytest.raises(PlanningError) as raised:
        Injector().produce_run(input, consumer)
    assert [issue.kind for issue in raised.value.issues] == [IssueKind.MISSING_BINDING]


def test_the_text_of_an_issue_names_the_axis_without_a_choice() -> None:
    module = ModuleDef()
    module.many(Config).add_value(Config("prod")).tagged(Repo.Prod)

    with pytest.raises(PlanningError) as raised:
        Injector().plan(PlannerInput.target([module], set[Config]))

    (issue,) = raised.value.issues
    assert issue.kind is IssueKind.UNSET_AXIS
    assert "\n    axis without a choice: repo\n" in str(issue)


def test_a_component_of_the_plan_wins_over_the_one_of_the_parent() -> None:
    outer = ModuleDef()
    outer.make(Config).using().value(Config("outer"))
    inner = ModuleDef()
    inner.make(Config).using().value(Config("inner"))
    inner.make(Service).using().type(Service)

    injector = Injector()
    with injector.produce(injector.plan(PlannerInput.target([outer], Config))) as parent:
        child_injector = Injector.inherit(parent)
        plan = child_injector.plan(PlannerInput.target([inner], Service))
        with child_injector.produce(plan) as child:
            assert child.get(Service).config.text == "inner"


def test_the_failure_of_a_provider_without_a_text_is_rendered_by_its_type_alone() -> None:
    def broken() -> Config:
        raise RuntimeError

    module = ModuleDef()
    module.make(Config).using().func(broken)
    injector = Injector()
    plan = injector.plan(PlannerInput.target([module], Config))

    with pytest.raises(ProvisioningError) as raised:
        injector.produce(plan)
    assert str(raised.value).endswith(": RuntimeError")
