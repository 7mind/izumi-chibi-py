"""
distage for Python: staged dependency injection.

A module describes every way to assemble an application, an activation selects one of them, and a
plan is computed from the declarations alone before anything is constructed.
"""

from izumi.distage.axis import Activation, Axis, StandardAxis
from izumi.distage.bindings import Binding, BindingKind, Module
from izumi.distage.dsl import ModuleDef
from izumi.distage.errors import (
    ActivationError,
    DefinitionError,
    DistageError,
    FactoryArgumentError,
    Issue,
    IssueKind,
    LocatorClosedError,
    MissingInstanceError,
    PlanningError,
    ProvisioningError,
    ReleaseError,
    SubcontextError,
)
from izumi.distage.factory import Factory
from izumi.distage.functoid import Functoid, Param, Passing
from izumi.distage.injector import Injector
from izumi.distage.keys import DIKey, Id
from izumi.distage.lifecycle import Lifecycle
from izumi.distage.locator import Locator
from izumi.distage.origin import Origin
from izumi.distage.plan import Plan, Step, StepKind
from izumi.distage.planner_input import PlannerInput
from izumi.distage.roots import Roots
from izumi.distage.subcontext import Subcontext
from izumi.distage.verify import Report, VerificationError

__all__ = [
    "Activation",
    "ActivationError",
    "Axis",
    "Binding",
    "BindingKind",
    "DIKey",
    "DefinitionError",
    "DistageError",
    "Factory",
    "FactoryArgumentError",
    "Functoid",
    "Id",
    "Injector",
    "Issue",
    "IssueKind",
    "Lifecycle",
    "Locator",
    "LocatorClosedError",
    "MissingInstanceError",
    "Module",
    "ModuleDef",
    "Origin",
    "Param",
    "Passing",
    "Plan",
    "PlannerInput",
    "PlanningError",
    "ProvisioningError",
    "ReleaseError",
    "Report",
    "Roots",
    "StandardAxis",
    "Step",
    "StepKind",
    "Subcontext",
    "SubcontextError",
    "VerificationError",
]
