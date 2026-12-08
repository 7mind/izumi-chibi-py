"""
Planning: a module is translated into a problem of `izumi.distage._solver`, and the answer of the
solver is translated back into a plan or into issues.

Which binding makes a key is decided by the solver and nowhere else: nothing here compares tags
with an activation. What this module adds is the meaning of Python definitions in terms of the
solver: scopes for subcontexts, optional parameters, automatic loggers, factories, modifications
and references.

The functions for the rest of the package are `plan`, `plan_for`, and, for verification,
`translate` with the `Translation` it returns.
"""

from __future__ import annotations

import heapq
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import assert_never

from izumi.distage import _solver as solver
from izumi.distage._solver import NONE, Status
from izumi.distage.axis import Activation, Axis
from izumi.distage.bindings import (
    Binding,
    BindingKind,
    FactoryImpl,
    FunctoidImpl,
    Module,
    RefImpl,
    ResourceImpl,
    SubcontextImpl,
    ValueImpl,
)
from izumi.distage.errors import DefinitionError, Issue, IssueKind, PlanningError
from izumi.distage.functoid import Functoid, Param, Passing
from izumi.distage.keys import DIKey
from izumi.distage.plan import Argument, Call, Plan, Source, Step, StepKind
from izumi.distage.planner_input import PlannerInput
from izumi.distage.roots import Roots

type Outside = Callable[[DIKey[object]], bool]
"""Tells which keys the surroundings of a plan provide: the parent locator, declared keys."""

# The scope of the module itself; every binding of a subcontext opens a further scope.
_TOP = 0
# The statuses of a key that has a component.
_PRESENT = frozenset({Status.BOUND, Status.IMPORTED, Status.DELEGATED})


def nothing_outside(_key: DIKey[object]) -> bool:
    """The surroundings of an injector without a parent locator: they provide nothing."""
    return False


# ---- axes ----


@dataclass(frozen=True, slots=True)
class AxisSpace:
    """
    The axes of one planning problem, numbered: those of the module and of the modules of its
    subcontexts, then those that an activation or exclusions add. The choices of an axis are
    numbered in the order of its declaration.
    """

    axes: tuple[type[Axis], ...]
    _axis_index: dict[type[Axis], int] = field(init=False, repr=False, compare=False)
    _choice_index: dict[Axis, int] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_axis_index", {axis: at for at, axis in enumerate(self.axes)})
        object.__setattr__(
            self,
            "_choice_index",
            {choice: at for axis in self.axes for at, choice in enumerate(axis)},
        )

    @staticmethod
    def of(module: Module, more: Iterable[Axis]) -> AxisSpace:
        """
        Collect the axes of a module and of further valid choices. Raises `DefinitionError` when
        two different axes have one name: texts could not tell them apart.
        """
        axes: dict[type[Axis], None] = dict.fromkeys(module.axes())
        # sorted, since the choices of an activation have no order that is the same in every process
        for choice in sorted(more, key=str):
            axes.setdefault(type(choice))
        by_name: dict[str, type[Axis]] = {}
        problems: list[str] = []
        for axis in axes:
            first = by_name.setdefault(axis.axis_name(), axis)
            if first is not axis:
                problems.append(
                    f'two axes are called "{axis.axis_name()}": '
                    f"{first.__module__}.{first.__qualname__} and "
                    f"{axis.__module__}.{axis.__qualname__}"
                )
        if problems:
            raise DefinitionError(problems, origin=None, key=None)
        return AxisSpace(tuple(axes))

    def point(self, choice: Axis) -> solver.Point:
        """Translate a choice of an axis of the space."""
        return solver.Point(self._axis_index[type(choice)], self._choice_index[choice])

    def points(self, choices: Iterable[Axis]) -> tuple[solver.Point, ...]:
        """Translate a valid conjunction of choices; the points are in the order of the axes."""
        return tuple(sorted((self.point(choice) for choice in choices), key=_axis_of))

    def activation(self, activation: Activation) -> solver.Activation:
        """Translate an activation whose axes are in the space."""
        choices = [solver.UNSET] * len(self.axes)
        for point in self.points(activation.choices):
            choices[point.axis] = point.choice
        return tuple(choices)

    def activation_of(self, activation: solver.Activation) -> Activation:
        """Translate an activation of the solver back; axes without a choice are left out."""
        return Activation(
            *(
                list(self.axes[axis])[choice]
                for axis, choice in enumerate(activation)
                if choice != solver.UNSET
            )
        )


def _axis_of(point: solver.Point) -> int:
    return point.axis


# ---- the translation of a module ----


@dataclass(frozen=True, slots=True)
class _Scope:
    """One module of the problem: the module itself, or the module of a subcontext."""

    # the scope in which the subcontext is bound; NONE for the module itself
    parent: int
    # the keys that the module binds as a component or as a set, whatever the tags
    bound: frozenset[DIKey[object]]
    # the local dependencies: the caller of a run supplies them
    local: frozenset[DIKey[object]]
    # the key of the subcontext itself, which is available inside it; None for the module itself
    own: DIKey[object] | None
    # what a run of the subcontext produces
    roots: tuple[DIKey[object], ...]


@dataclass(frozen=True, slots=True)
class _ScopedKey:
    scope: int
    key: DIKey[object]


@dataclass(frozen=True, slots=True)
class _Fixed:
    """A parameter whose argument does not depend on the solution."""

    param: Param
    source: Source


@dataclass(frozen=True, slots=True)
class _Needed:
    """A parameter that depends on a key of the problem: a component, or nothing if it is optional."""

    param: Param
    key: int


type _Wire = _Fixed | _Needed


@dataclass(frozen=True, slots=True)
class Slot:
    """A binding of the problem: a binding of a module in one scope."""

    binding: Binding
    # the position of the binding in its module
    position: int
    # the scope that the binding of a subcontext opens, or NONE
    opens: int
    # how the parameters of the binding get their arguments
    wires: tuple[_Wire, ...]


def _bound(module: Module) -> frozenset[DIKey[object]]:
    return frozenset(
        binding.key for binding in module.bindings if binding.kind is not BindingKind.MODIFY
    )


class _Translator:
    """The state of one translation of a module."""

    def __init__(self, space: AxisSpace, outside: Outside) -> None:
        self._space = space
        self._outside = outside
        self._keys: list[_ScopedKey] = []
        self._key_index: dict[_ScopedKey, int] = {}
        self._scopes: list[_Scope] = []
        self._scope_keys: list[list[int]] = []
        # the modules whose bindings are still to add, each with its scope
        self._pending: list[tuple[int, Module]] = []
        self._slots: list[Slot] = []
        self._bindings: list[solver.Binding] = []
        self._sets: set[int] = set()
        # the position of the first binding of a key in its module
        self._first: dict[int, int] = {}

    def translate(
        self, module: Module, roots: Roots, consumer: Functoid[object] | None
    ) -> Translation:
        self._open(_Scope(NONE, _bound(module), frozenset(), None, ()), module)
        # scope by scope: the bindings of a module keep their order, which is all that matters
        done = 0
        while done < len(self._pending):
            scope, pending = self._pending[done]
            done += 1
            for position, binding in enumerate(pending.bindings):
                self._add(scope, position, binding)
        problem_roots = self._roots(module, roots, consumer)

        # a fallback may add a key to the enclosing scope, so the keys grow while they are visited
        provided: list[bool] = []
        fallback: list[int] = []
        at = 0
        while at < len(self._keys):
            scoped = self._keys[at]
            inside = self._scopes[scoped.scope]
            if scoped.scope == _TOP:
                provided.append(self._outside(scoped.key))
                fallback.append(NONE)
            elif scoped.key in inside.local or scoped.key == inside.own:
                provided.append(True)
                fallback.append(NONE)
            else:
                provided.append(False)
                fallback.append(self._key(inside.parent, scoped.key))
            at += 1
        keys = len(self._keys)
        problem = solver.Problem(
            axes=tuple(len(axis) for axis in self._space.axes),
            keys=keys,
            bindings=tuple(self._bindings),
            is_set=tuple(key in self._sets for key in range(keys)),
            provided=tuple(provided),
            fallback=tuple(fallback),
            roots=problem_roots,
        )
        # The module is valid by construction, so a problem that the solver refuses is a defect of
        # this translation: its ValueError is not caught.
        return Translation(
            space=self._space,
            keys=tuple(self._keys),
            scopes=tuple(self._scopes),
            scope_keys=tuple(tuple(of_scope) for of_scope in self._scope_keys),
            slots=tuple(self._slots),
            first=tuple(self._first.get(key, NONE) for key in range(keys)),
            compiled=solver.compile(problem),
        )

    def _key(self, scope: int, key: DIKey[object]) -> int:
        scoped = _ScopedKey(scope, key)
        at = self._key_index.get(scoped)
        if at is None:
            at = len(self._keys)
            self._key_index[scoped] = at
            self._keys.append(scoped)
            self._scope_keys[scope].append(at)
        return at

    def _open(self, scope: _Scope, module: Module) -> int:
        at = len(self._scopes)
        self._scopes.append(scope)
        self._scope_keys.append([])
        self._pending.append((at, module))
        return at

    def _available(self, scope: int, key: DIKey[object]) -> bool:
        """
        Report whether a key can have a component in a scope at all: a binding of it exists there
        or in an enclosing scope, whatever its tags; or it is a local dependency or the own key of
        a subcontext on the way; or the surroundings provide it.
        """
        at = scope
        while at != NONE:
            here = self._scopes[at]
            if key in here.bound or key in here.local or key == here.own:
                return True
            at = here.parent
        return self._outside(key)

    def _add(self, scope: int, position: int, binding: Binding) -> None:
        key = self._key(scope, binding.key)
        self._first.setdefault(key, position)
        match binding.kind:
            case BindingKind.SET:
                self._sets.add(key)
                return
            case BindingKind.ELEMENT:
                self._sets.add(key)
                kind = solver.Kind.ELEMENT
            case BindingKind.MODIFY:
                kind = solver.Kind.MUTATE
            case BindingKind.MAKE:
                kind = solver.Kind.DEFINE
            case _:
                assert_never(binding.kind)
        opens = NONE
        target = NONE
        wires: tuple[_Wire, ...] = ()
        references: tuple[solver.Dep, ...] = ()
        implementation = binding.implementation
        match implementation:
            case ValueImpl():
                pass
            case FunctoidImpl(functoid):
                if binding.kind is BindingKind.MODIFY:
                    wires = self._modifier_wires(scope, binding.key, functoid.params)
                else:
                    wires = tuple(self._wire(scope, param) for param in functoid.params)
            case ResourceImpl(lifecycle):
                wires = tuple(self._wire(scope, param) for param in lifecycle.acquire.params)
            case FactoryImpl(functoid):
                wires = tuple(self._factory_wire(scope, param) for param in functoid.params)
            case RefImpl(referred, weak):
                if weak:
                    assert binding.kind is BindingKind.ELEMENT, f"a weak reference: {binding}"
                    kind = solver.Kind.WEAK_ELEMENT
                    target = self._key(scope, referred)
                else:
                    references = (solver.Dep(self._key(scope, referred), optional=False),)
            case SubcontextImpl(module, local_keys, result):
                # the subcontext needs, through its scope, what its runs produce
                inner = _Scope(scope, _bound(module), frozenset(local_keys), binding.key, (result,))
                opens = self._open(inner, module)
                references = (solver.Dep(self._key(opens, result), optional=False),)
            case None:
                raise AssertionError(f"a binding without an implementation: {binding}")
            case _:
                assert_never(implementation)
        needed = tuple(
            solver.Dep(wire.key, wire.param.optional) for wire in wires if isinstance(wire, _Needed)
        )
        self._bindings.append(
            solver.Binding(
                key, kind, self._space.points(binding.tags), (*references, *needed), target
            )
        )
        self._slots.append(Slot(binding, position, opens, wires))

    def _wire(self, scope: int, param: Param) -> _Wire:
        """A parameter is a dependency, unless it is a logger that nothing can provide."""
        if param.auto_logger and not self._available(scope, param.key):
            return _Fixed(param, Source.LOGGER)
        return _Needed(param, self._key(scope, param.key))

    def _factory_wire(self, scope: int, param: Param) -> _Wire:
        """
        A parameter of a factory is injected if its key can have a component; otherwise the
        caller of the factory supplies it. Automatic loggers come first. A dependency that is not
        passed cannot be supplied by a caller: it stays a dependency.
        """
        wire = self._wire(scope, param)
        if (
            isinstance(wire, _Needed)
            and param.passing is not Passing.NOT_PASSED
            and not self._available(scope, param.key)
        ):
            return _Fixed(param, Source.ASSISTED)
        return wire

    def _modifier_wires(
        self, scope: int, modified: DIKey[object], params: tuple[Param, ...]
    ) -> tuple[_Wire, ...]:
        """
        The first parameter of a modification receives the component. A further parameter of the
        modified key receives it too: the component is at hand, so that is no dependency.
        """
        assert params, f"a modification of {modified} without a parameter"
        others = (
            _Fixed(param, Source.SELF) if param.key == modified else self._wire(scope, param)
            for param in params[1:]
        )
        return (_Fixed(params[0], Source.SELF), *others)

    def _roots(
        self, module: Module, roots: Roots, consumer: Functoid[object] | None
    ) -> tuple[solver.Root, ...]:
        """
        Translate the roots, each key once: the given keys are required; with
        `Roots.everything()` every key of the module is an optional root; the parameters of a
        consumer are roots as its dependencies would be.
        """
        optional: dict[DIKey[object], bool] = dict.fromkeys(roots.keys, False)
        if roots.is_everything:
            bound = module.keys()
            optional.update((key, True) for key in bound if key not in optional)
        if consumer is not None:
            for param in consumer.params:
                if param.auto_logger and not self._available(_TOP, param.key):
                    continue
                optional[param.key] = optional.get(param.key, True) and param.optional
        return tuple(solver.Root(self._key(_TOP, key), flag) for key, flag in optional.items())


def translate(
    module: Module,
    roots: Roots,
    consumer: Functoid[object] | None,
    space: AxisSpace,
    outside: Outside,
) -> Translation:
    """
    Translate a module into a problem of the solver.

    The module of a subcontext becomes a scope of its own inside the same problem. A key of such
    a scope that nothing binds there falls back to the same key of the enclosing scope; the local
    dependencies and the subcontext itself are available without a binding. That is all it takes
    for planning and verification to cover subcontexts.

    `consumer` is a function whose parameters are roots besides `roots`, or `None`. `space` holds
    the axes of the module; `outside` tells which keys the surroundings provide.
    """
    return _Translator(space, outside).translate(module, roots, consumer)


# ---- the translation of the answer ----


@dataclass(frozen=True, slots=True)
class Translation:
    """
    A module translated into a problem of the solver, with what translates an answer back.

    The keys of the problem are keys in scopes; `scope_keys` lists those of every scope. `slots`
    are the bindings of the problem, in its order. `first` is the position of the first binding of
    a key in its module, or NONE.
    """

    space: AxisSpace
    keys: tuple[_ScopedKey, ...]
    scopes: tuple[_Scope, ...]
    scope_keys: tuple[tuple[int, ...], ...]
    slots: tuple[Slot, ...]
    first: tuple[int, ...]
    compiled: solver.Compiled

    def roots(self) -> tuple[DIKey[object], ...]:
        """The keys that planning starts from, in their order."""
        return tuple(self.keys[root.key].key for root in self.compiled.problem.roots)

    # ---- issues ----

    def issues(self, solution: solver.Solution) -> tuple[Issue, ...]:
        """Translate the failures of a solution."""
        return tuple(self.issue(solution, found) for found in solution.issues)

    def issue(self, solution: solver.Solution, found: solver.Issue) -> Issue:
        """
        Translate one failure of a solution, with the path from a root and the bindings
        concerned.
        """
        bindings = [self.slots[binding].binding for binding in found.bindings]
        axis: type[Axis] | None = None
        cycle: tuple[DIKey[object], ...] = ()
        match found.kind:
            case solver.IssueKind.MISSING:
                kind = IssueKind.MISSING_BINDING
                # who asks for it: past the keys of subcontexts that only pass the question on
                child, parent = found.key, solution.parent[found.key]
                while parent != NONE and solution.status[parent] is Status.DELEGATED:
                    child, parent = parent, solution.parent[parent]
                if parent != NONE:
                    bindings.extend(self._asking(solution, parent, child, required=True))
            case solver.IssueKind.CONFLICT:
                kind = IssueKind.CONFLICTING_BINDINGS
            case solver.IssueKind.UNDETERMINED_ELEMENT | solver.IssueKind.UNDETERMINED_MUTATOR:
                kind = IssueKind.UNSET_AXIS
                axis = self.space.axes[found.axis]
            case solver.IssueKind.MUTATOR_WITHOUT_DEFINITION:
                kind = IssueKind.MODIFICATION_WITHOUT_BINDING
            case solver.IssueKind.CYCLE:
                kind = IssueKind.DEPENDENCY_CYCLE
                cycle = self._circle(found.cycle)
                for at, key in enumerate(found.cycle):
                    following = found.cycle[(at + 1) % len(found.cycle)]
                    bindings.extend(self._asking(solution, key, following, required=False))
            case _:
                assert_never(found.kind)
        return Issue(
            kind=kind,
            key=self.keys[found.key].key,
            path=self._path(solution.path(found.key)),
            bindings=tuple(bindings),
            axis=axis,
            cycle=cycle,
        )

    def _selected(self, solution: solver.Solution, key: int) -> tuple[int, ...]:
        """The bindings that a solution uses for a key: definition, modifications, elements."""
        definition = solution.definition[key]
        made = () if definition == NONE else (definition,)
        return (*made, *solution.mutators[key], *solution.members[key])

    def _asking(
        self, solution: solver.Solution, key: int, needed: int, required: bool
    ) -> list[Binding]:
        """
        The selected bindings of a key that ask for another key. With `required`, only those that
        cannot do without it; otherwise also those that take it if it is there: an optional
        dependency and a weak reference are edges of a cycle, and neither makes a key missing.
        """
        bindings = self.compiled.problem.bindings
        return [
            self.slots[binding].binding
            for binding in self._selected(solution, key)
            if (not required and bindings[binding].target == needed)
            or any(
                dep.key == needed and not (required and dep.optional)
                for dep in bindings[binding].deps
            )
        ]

    def _path(self, keys: Iterable[int]) -> tuple[DIKey[object], ...]:
        """
        Translate a path through the scopes. Where a key of a subcontext falls back to the same
        key of the enclosing module, the key is named once.
        """
        path: list[DIKey[object]] = []
        for key in keys:
            named = self.keys[key].key
            if not path or path[-1] != named:
                path.append(named)
        return tuple(path)

    def _circle(self, keys: Iterable[int]) -> tuple[DIKey[object], ...]:
        """Translate a cycle: a path whose last key depends on the first."""
        circle = self._path(keys)
        if len(circle) > 1 and circle[-1] == circle[0]:
            # the fallback of a key closes the circle: the key is named once
            return circle[:-1]
        return circle

    # ---- plans ----

    def plan(self, activation: Activation, solution: solver.Solution) -> Plan:
        """Build the plan of a successful solution."""
        assert solution.ok, "a solution with issues has no plan"
        # The scope of a subcontext has a higher number than the scope that binds it, so the plan
        # of every run exists when the step of its subcontext is built.
        plans: dict[int, Plan] = {}
        for scope in reversed(range(len(self.scopes))):
            plans[scope] = self._scope_plan(scope, activation, solution, plans)
        return plans[_TOP]

    def _scope_plan(
        self, scope: int, activation: Activation, solution: solver.Solution, runs: dict[int, Plan]
    ) -> Plan:
        """Build the plan of one scope: of the module itself, or of the runs of a subcontext."""
        status = solution.status
        problem = self.compiled.problem
        present = [key for key in self.scope_keys[scope] if status[key] in _PRESENT]
        needs = {key: self._needs(scope, key, solution) for key in present}
        steps: list[Step] = []
        for key in self._order(present, needs, solution):
            named = self.keys[key].key
            dependencies = tuple(self.keys[needed].key for needed in needs[key])
            definition: Call | None = None
            modifications: tuple[Call, ...] = ()
            elements: tuple[Call, ...] = ()
            subplan: Plan | None = None
            if status[key] is Status.IMPORTED and named in self.scopes[scope].local:
                kind = StepKind.LOCAL
            elif status[key] is not Status.BOUND:
                kind = StepKind.IMPORT
            elif problem.is_set[key]:
                kind = StepKind.SET
                elements = tuple(self._call(member, solution) for member in solution.members[key])
            else:
                kind = StepKind.MAKE
                selected = solution.definition[key]
                definition = self._call(selected, solution)
                modifications = tuple(self._call(by, solution) for by in solution.mutators[key])
                opened = self.slots[selected].opens
                if opened != NONE:
                    subplan = runs[opened]
            steps.append(
                Step(named, kind, definition, modifications, elements, dependencies, subplan)
            )
        if scope == _TOP:
            roots = tuple(
                self.keys[root.key].key for root in problem.roots if status[root.key] in _PRESENT
            )
        else:
            roots = self.scopes[scope].roots
        return Plan(roots, activation, tuple(steps))

    def _call(self, binding: int, solution: solver.Solution) -> Call:
        """A selected binding with the sources of its arguments."""
        slot = self.slots[binding]
        arguments: list[Argument] = []
        for wire in slot.wires:
            match wire:
                case _Fixed(param, source):
                    arguments.append(Argument(param, source))
                case _Needed(param, key):
                    if solution.status[key] in _PRESENT:
                        arguments.append(Argument(param, Source.COMPONENT))
                    else:
                        assert solution.status[key] is Status.ABSENT and param.optional, (
                            f"the plan has no component for the parameter {param.name!r} "
                            f"of {slot.binding}"
                        )
                        arguments.append(Argument(param, Source.ABSENT))
                case _:
                    assert_never(wire)
        return Call(slot.binding, tuple(arguments))

    def _needs(self, scope: int, key: int, solution: solver.Solution) -> tuple[int, ...]:
        """
        The keys of a scope whose components a key of that scope needs, each once: the
        dependencies of its selected bindings that have a component, and the targets of its
        retained weak references. A subcontext needs, in the scope that binds it, what its runs
        take from there.
        """
        problem = self.compiled.problem
        status = solution.status
        needs: dict[int, None] = {}

        def add(needed: int) -> None:
            if self.keys[needed].scope == scope and status[needed] in _PRESENT:
                needs.setdefault(needed)

        for binding in self._selected(solution, key):
            opened = self.slots[binding].opens
            if opened != NONE:
                for inner in self.scope_keys[opened]:
                    if status[inner] is Status.DELEGATED:
                        add(problem.fallback[inner])
                continue
            bound = problem.bindings[binding]
            if bound.target != NONE:
                add(bound.target)
            for dep in bound.deps:
                add(dep.key)
        return tuple(needs)

    def _order(
        self, present: list[int], needs: dict[int, tuple[int, ...]], solution: solver.Solution
    ) -> list[int]:
        """
        Order the keys of a scope that have a component so that every key comes after the keys it
        needs. Among the keys that could come next, the one that the module defines first is
        taken; what comes from outside precedes everything.
        """

        def priority(key: int) -> int:
            if solution.status[key] is not Status.BOUND:
                return NONE
            definition = solution.definition[key]
            return self.first[key] if definition == NONE else self.slots[definition].position

        waiting = {key: len(needs[key]) for key in present}
        dependents: dict[int, list[int]] = {key: [] for key in present}
        for key in present:
            for needed in needs[key]:
                dependents[needed].append(key)
        ready = [(priority(key), key) for key in present if not needs[key]]
        heapq.heapify(ready)
        order: list[int] = []
        while ready:
            _, key = heapq.heappop(ready)
            order.append(key)
            for dependent in dependents[key]:
                waiting[dependent] -= 1
                if waiting[dependent] == 0:
                    heapq.heappush(ready, (priority(dependent), dependent))
        assert len(order) == len(present), "a successful solution has no cycle"
        return order


# ---- planning ----


def plan(input: PlannerInput, outside: Outside) -> Plan:
    """
    Decide which bindings of the module construct the roots under the activation, and in which
    order. No provider runs: a plan is computed from the declared dependencies alone.

    Raises `DefinitionError` for two axes with one name, and `PlanningError` with every defect
    found.
    """
    return _plan(input, None, outside)


def plan_for(input: PlannerInput, consumer: Functoid[object], outside: Outside) -> Plan:
    """
    Plan as `plan` does, with the parameters of `consumer` added to the roots: a required
    parameter is a required root and an optional parameter an optional one, which the plan lacks
    if nothing gives its key a component. A parameter that is an unnamed `logging.Logger` is not a
    root unless a binding or the surroundings can provide a logger: its argument is the logger of
    the consumer.

    This is what running a function against a module needs before anything is constructed.
    """
    return _plan(input, consumer, outside)


def _plan(input: PlannerInput, consumer: Functoid[object] | None, outside: Outside) -> Plan:
    space = AxisSpace.of(input.module, input.activation.choices)
    translation = translate(input.module, input.roots, consumer, space, outside)
    solution = translation.compiled.solve(space.activation(input.activation))
    if not solution.ok:
        raise PlanningError(input.activation, translation.roots(), translation.issues(solution))
    return translation.plan(input.activation, solution)
