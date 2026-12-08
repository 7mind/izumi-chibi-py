"""
The fixed list of mutants.

A mutant belongs here when it changes behaviour that a specification states: an equivalent change
(one that only costs time, say) would survive by right. A fragment is whole lines with their
indentation and occurs exactly once in its file.
"""

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True)
class Mutant:
    """One change that the tests are expected to notice."""

    name: str
    file: str
    """The file that is changed, relative to the root of the project."""
    old: str
    """Occurs exactly once in `file`; it is replaced by `new`."""
    new: str
    tests: tuple[str, ...]
    """The targets of pytest; the mutant must make a test of them fail."""


PROBLEM: Final = "src/izumi/distage/_solver/problem.py"
SOLVE: Final = "src/izumi/distage/_solver/solve.py"
VERIFY: Final = "src/izumi/distage/_solver/verify.py"

CLI_PARSER: Final = "src/izumi/distage/cli/parser.py"
CLI_FORMAT: Final = "src/izumi/distage/cli/format.py"
CLI_ARG_DEF: Final = "src/izumi/distage/cli/arg_def.py"
CLI_ARGS: Final = "src/izumi/distage/cli/args.py"
CLI_PARSER_DEF: Final = "src/izumi/distage/cli/parser_def.py"
CLI_QUOTE: Final = "src/izumi/distage/cli/quote.py"

KEYS: Final = "src/izumi/distage/keys.py"
AXIS: Final = "src/izumi/distage/axis.py"
ORIGIN: Final = "src/izumi/distage/origin.py"
ROOTS: Final = "src/izumi/distage/roots.py"
PLANNER_INPUT: Final = "src/izumi/distage/planner_input.py"
FUNCTOID: Final = "src/izumi/distage/functoid.py"
LIFECYCLE: Final = "src/izumi/distage/lifecycle.py"
BINDINGS: Final = "src/izumi/distage/bindings.py"
DSL: Final = "src/izumi/distage/dsl.py"

PLANNER: Final = "src/izumi/distage/_planner.py"
PLAN: Final = "src/izumi/distage/plan.py"
ERRORS: Final = "src/izumi/distage/errors.py"
VERIFY_API: Final = "src/izumi/distage/verify.py"
INJECTOR: Final = "src/izumi/distage/injector.py"
PROVISION: Final = "src/izumi/distage/_provision.py"
LOCATOR: Final = "src/izumi/distage/locator.py"
FACTORY: Final = "src/izumi/distage/factory.py"
SUBCONTEXT: Final = "src/izumi/distage/subcontext.py"

R_LAUNCHER: Final = "src/izumi/distage/roles/launcher.py"
R_INFO: Final = "src/izumi/distage/roles/info.py"
R_ROLE: Final = "src/izumi/distage/roles/role.py"
R_ERRORS: Final = "src/izumi/distage/roles/errors.py"
R_SHUTDOWN: Final = "src/izumi/distage/roles/shutdown.py"
R_ACTIVATION: Final = "src/izumi/distage/roles/activation.py"
R_LOGS: Final = "src/izumi/distage/roles/logs.py"
R_BUNDLED: Final = "src/izumi/distage/roles/bundled.py"
R_CHECK: Final = "src/izumi/distage/roles/check.py"

# the tests of the solver, with the replay of the answers of upstream
SOLVER_TESTS: Final = (
    "tests/mutants_found/test_solver.py",
    "tests/solver",
    "tests/conformance/test_replay.py",
)
# the tests of the definition layer
DEFINITION_TESTS: Final = ("tests/definition", "tests/mutants_found/test_definition.py")
# the tests of planning, verification and provisioning through the public API
HIGH_TESTS: Final = ("tests/mutants_found/test_planning.py", "tests/provision", "tests/planner")
# the tests of the roles in one process; those that start processes are slow and depend on signals
ROLES_TESTS: Final = (
    "tests/mutants_found/test_roles.py",
    "tests/roles/test_bundled.py",
    "tests/roles/test_check.py",
    "tests/roles/test_errors.py",
    "tests/roles/test_examples.py",
    "tests/roles/test_failures.py",
    "tests/roles/test_launch.py",
    "tests/roles/test_logging.py",
    "tests/roles/test_main.py",
    "tests/roles/test_old_defects.py",
    "tests/roles/test_stopping.py",
)
# the tests of the command line, with the replay of the answers of the upstream parser
CLI_TESTS: Final = ("tests/cli", "tests/conformance/clicorpus", "tests/mutants_found/test_cli.py")

SOLVER_MUTANTS: Final = (
    # ---- the selection rule (docs/activation-semantics.md) ----
    Mutant(
        name="rule: a sole candidate is taken only when satisfied",
        file=SOLVE,
        old=("        definition = valid[0]\n        undetermined = sole is State.UNDETERMINED\n"),
        new=(
            "        if sole is State.SATISFIED:\n"
            "            definition = valid[0]\n"
            "        undetermined = sole is State.UNDETERMINED\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="rule: the most specific candidate need not be satisfied",
        file=SOLVE,
        old=(
            "            if evaluate(tags, activation)[0] is not State.SATISFIED:\n"
            "                continue\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="rule: equal tag sets count as included",
        file=PROBLEM,
        old="    return len(smaller) < len(larger) and all(point in larger for point in smaller)\n",
        new="    return len(smaller) <= len(larger) and all(point in larger for point in smaller)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="rule: more tags win, inclusion is not required",
        file=PROBLEM,
        old="    return len(smaller) < len(larger) and all(point in larger for point in smaller)\n",
        new="    return len(smaller) < len(larger)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="rule: a contradicted binding stays a candidate",
        file=SOLVE,
        old=(
            "        if state is State.CONTRADICTED:\n"
            "            continue\n"
            "        if state is State.UNDETERMINED and split_mode:\n"
        ),
        new="        if state is State.UNDETERMINED and split_mode:\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="rule: another choice of the axis does not contradict",
        file=PROBLEM,
        old=("        if choice != UNSET:\n            return State.CONTRADICTED, NONE\n"),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="rule: a tag on an unset axis counts as satisfied",
        file=PROBLEM,
        old=(
            "        if state is State.SATISFIED:\n"
            "            state, unset = State.UNDETERMINED, tag.axis\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    # ---- sets and mutators ----
    Mutant(
        name="sets: an element on an unset axis becomes a member",
        file=SOLVE,
        old="                issues.append(Issue(IssueKind.UNDETERMINED_ELEMENT, key, (element,), axis, ()))\n",
        new="                members.append(element)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="sets: a contradicted element stays a member",
        file=SOLVE,
        old=("            if state is State.SATISFIED:\n                members.append(element)\n"),
        new=(
            "            if state is not State.UNDETERMINED:\n"
            "                members.append(element)\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="sets: a set without active elements is missing",
        file=SOLVE,
        old="        return Resolution(Outcome.BOUND, NONE, (), tuple(members), False, (), NONE)\n",
        new=(
            "        outcome = Outcome.BOUND if members else Outcome.MISSING\n"
            "        return Resolution(outcome, NONE, (), tuple(members), False, (), NONE)\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="sets: the members are listed last first",
        file=SOLVE,
        old="        return Resolution(Outcome.BOUND, NONE, (), tuple(members), False, (), NONE)\n",
        new="        return Resolution(Outcome.BOUND, NONE, (), tuple(members[::-1]), False, (), NONE)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="mutators: a mutator on an unset axis is dropped silently",
        file=SOLVE,
        old="            issues.append(Issue(IssueKind.UNDETERMINED_MUTATOR, key, (mutator,), axis, ()))\n",
        new="            pass\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="mutators: a contradicted mutator is applied",
        file=SOLVE,
        old=("        if state is State.SATISFIED:\n            mutators.append(mutator)\n"),
        new=("        if state is not State.UNDETERMINED:\n            mutators.append(mutator)\n"),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="mutators: a mutator without a definition is accepted",
        file=SOLVE,
        old=("    if mutators:\n        return _failed(\n"),
        new=("    if False:\n        return _failed(\n"),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="mutators: the mutators are applied last first",
        file=SOLVE,
        old="        return _settled(Outcome.BOUND, definition, tuple(mutators), undetermined)\n",
        new="        return _settled(Outcome.BOUND, definition, tuple(mutators[::-1]), undetermined)\n",
        tests=SOLVER_TESTS,
    ),
    # ---- reachability ----
    Mutant(
        name="reach: dependencies of mutators are not followed",
        file=SOLVE,
        old=(
            "        for mutator in resolution.mutators:\n"
            "            yield from bindings[mutator].deps\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="reach: dependencies of set members are not followed",
        file=SOLVE,
        old=(
            "        for member in resolution.members:\n"
            "            yield from bindings[member].deps\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="reach: a fallback key is ignored",
        file=SOLVE,
        old=(
            "    if problem.fallback[key] != NONE:\n"
            "        return _settled(Outcome.DELEGATED, NONE, (), False)\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="reach: a provided key counts as missing",
        file=SOLVE,
        old=(
            "    if problem.provided[key]:\n"
            "        return _settled(Outcome.IMPORTED, NONE, (), False)\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="reach: a provided key is imported although it has a fallback",
        file=SOLVE,
        old=(
            "    if problem.fallback[key] != NONE:\n"
            "        return _settled(Outcome.DELEGATED, NONE, (), False)\n"
            "    if problem.provided[key]:\n"
            "        return _settled(Outcome.IMPORTED, NONE, (), False)\n"
        ),
        new=(
            "    if problem.provided[key]:\n"
            "        return _settled(Outcome.IMPORTED, NONE, (), False)\n"
            "    if problem.fallback[key] != NONE:\n"
            "        return _settled(Outcome.DELEGATED, NONE, (), False)\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="reach: an unbound key is accepted",
        file=SOLVE,
        old="    return _settled(Outcome.MISSING, NONE, (), False)\n",
        new="    return _settled(Outcome.IMPORTED, NONE, (), False)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="reach: an imported key is reported as bound",
        file=SOLVE,
        old=(
            "                case Outcome.IMPORTED:\n"
            "                    status[key] = Status.IMPORTED\n"
        ),
        new=(
            "                case Outcome.IMPORTED:\n"
            "                    status[key] = Status.BOUND\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="reach: a cycle is not reported",
        file=SOLVE,
        old="            self._issues.append(Issue(IssueKind.CYCLE, key, (), NONE, cycle))\n",
        new="            del cycle\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="order: a key is listed before its dependencies",
        file=SOLVE,
        old=(
            "                dependents[target].append(key)\n"
            "                waiting_for[key] += 1\n"
        ),
        new=(
            "                dependents[key].append(target)\n"
            "                waiting_for[target] += 1\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="order: among the keys that could come next the one reached last comes first",
        file=SOLVE,
        old="            key = self._reached[heapq.heappop(ready)]\n",
        new="            key = self._reached[ready.pop(ready.index(max(ready)))]\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="order: a delegating key is listed before its fallback",
        file=SOLVE,
        old=(
            "            if status[stand_in] in PRESENT:\n"
            "                yield stand_in, False\n"
            "            return\n"
        ),
        new="            return\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="report: a definition selected on an unset axis is not reported",
        file=SOLVE,
        old="        undetermined = sole is State.UNDETERMINED\n",
        new="        undetermined = False\n",
        tests=SOLVER_TESTS,
    ),
    # ---- validation of a problem ----
    Mutant(
        name="compile: two points on one axis are accepted in a binding and in an exclusion",
        file=PROBLEM,
        old=(
            "        elif point.axis in seen:\n"
            '            defects.append(f"{owner} has two {noun}s on axis {point.axis}")\n'
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="compile: a choice that its axis does not have is accepted",
        file=PROBLEM,
        old="        if not (0 <= point.axis < len(axes) and 0 <= point.choice < axes[point.axis]):\n",
        new="        if not 0 <= point.axis < len(axes):\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="compile: a definition of a set key is accepted",
        file=PROBLEM,
        old=(
            "                if is_set:\n"
            '                    errors.append(f"binding {at} defines the set key {binding.key}")\n'
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="compile: a mutator of a set key is accepted",
        file=PROBLEM,
        old=(
            "                if is_set:\n"
            '                    errors.append(f"binding {at} mutates the set key {binding.key}")\n'
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="compile: an element of a key that is not a set is accepted",
        file=PROBLEM,
        old=(
            "                if not is_set:\n"
            "                    errors.append(\n"
            '                        f"binding {at} is an element of key {binding.key}, which is not a set"\n'
            "                    )\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="compile: a weak element of a key that is not a set is accepted",
        file=PROBLEM,
        old=(
            "                if not is_set:\n"
            "                    errors.append(\n"
            '                        f"binding {at} is a weak element of key {binding.key}, which is not a set"\n'
            "                    )\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="compile: a weak element with dependencies is accepted",
        file=PROBLEM,
        old=(
            "                if binding.deps:\n"
            '                    errors.append(f"binding {at} is a weak element and has dependencies")\n'
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="compile: a target on a binding that is not a weak element is accepted",
        file=PROBLEM,
        old="        if binding.kind is not Kind.WEAK_ELEMENT and binding.target != NONE:\n",
        new="        if False:\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="compile: a key that falls back to itself is accepted",
        file=PROBLEM,
        old="        if fallback != NONE and (not is_key(fallback) or fallback == key):\n",
        new="        if fallback != NONE and not is_key(fallback):\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="compile: an activation with a choice that its axis does not have is accepted",
        file=PROBLEM,
        old="        if choice != UNSET and not 0 <= choice < problem.axes[axis]:\n",
        new="        if False:\n",
        tests=SOLVER_TESTS,
    ),
    # ---- optional dependencies and optional roots (spec-solver §3) ----
    Mutant(
        name="optional: a missing key that only optional edges reach has failed",
        file=SOLVE,
        old="                    status[key] = Status.FAILED if self._required[key] else Status.ABSENT\n",
        new="                    status[key] = Status.FAILED\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="optional: a missing key that something requires is no issue",
        file=SOLVE,
        old="            if issue.kind is not IssueKind.MISSING or self._required[issue.key]\n",
        new="            if issue.kind is not IssueKind.MISSING\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="optional: an optional dependency requires its key",
        file=SOLVE,
        old=("        if not dep.optional:\n            self._required[key] = True\n"),
        new=("        if True:\n            self._required[key] = True\n"),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="optional: an optional root requires its key",
        file=SOLVE,
        old="            self._follow(NONE, Dep(root.key, root.optional))\n",
        new="            self._follow(NONE, Dep(root.key, False))\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="optional: a key that delegates to an absent key stays delegated",
        file=SOLVE,
        old=("            if status[key] is Status.ABSENT:\n                for link in chain:\n"),
        new=("            if False:\n                for link in chain:\n"),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="optional: a fallback is required also when its key is not",
        file=SOLVE,
        old="        yield Dep(problem.fallback[key], not required)\n",
        new="        yield Dep(problem.fallback[key], False)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="optional: a requirement that arrives after the walk does not reach the fallback",
        file=SOLVE,
        old="        self._require_through_fallbacks()\n",
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="optional: the parent of a key is the first edge, also when a later one requires it",
        file=SOLVE,
        old=(
            "            if not on_path and not self._anchored[key]:\n"
            "                self._anchored[key] = True\n"
            "                self._parent[key] = source\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    # ---- weak elements (spec-solver §4) ----
    Mutant(
        name="weak: a weak element is retained whatever became of its target",
        file=SOLVE,
        old="                    or status[bindings[member].target] in PRESENT\n",
        new="                    or True\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="weak: a weak element is never a member",
        file=SOLVE,
        old=(
            "                    if bindings[member].kind is not Kind.WEAK_ELEMENT\n"
            "                    or status[bindings[member].target] in PRESENT\n"
        ),
        new="                    if bindings[member].kind is not Kind.WEAK_ELEMENT\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="weak: a weak element whose target is reached without a value is retained",
        file=SOLVE,
        old="                    or status[bindings[member].target] in PRESENT\n",
        new="                    or status[bindings[member].target] is not Status.UNREACHED\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="weak: a weak reference reaches its target",
        file=SOLVE,
        old=(
            "        for member in resolution.members:\n"
            "            yield from bindings[member].deps\n"
        ),
        new=(
            "        for member in resolution.members:\n"
            "            yield from bindings[member].deps\n"
            "            if bindings[member].kind is Kind.WEAK_ELEMENT:\n"
            "                yield Dep(bindings[member].target, True)\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="weak: a retained weak element is no edge for the order and for cycles",
        file=SOLVE,
        old=(
            "        for member in self._members[key]:\n"
            "            if bindings[member].kind is Kind.WEAK_ELEMENT:\n"
            "                yield bindings[member].target, True\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="weak: a cycle that the walk found is reported again by the search through weak elements",
        file=SOLVE,
        old="                    if weak or weak_so_far[-1] > weak_so_far[at]:\n",
        new="                    if True:\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="weak: a cycle is reported only when the weak reference closes it",
        file=SOLVE,
        old="                    if weak or weak_so_far[-1] > weak_so_far[at]:\n",
        new="                    if weak:\n",
        tests=SOLVER_TESTS,
    ),
    # ---- the verifier (docs/activation-semantics.md, "Verification"; spec-solver §5) ----
    Mutant(
        name="verify: a more general partial activation is dropped in favour of a specific one",
        file=VERIFY,
        old=(
            "                decided & there == there\n"
            "                and packed & there == other.packed\n"
        ),
        new=(
            "                there & decided == decided\n"
            "                and other.packed & decided == packed\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a partial activation that reaches a key optionally covers one that requires it",
        file=VERIFY,
        old="                and (entry.required or not required)\n",
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a new optional partial activation drops the required ones inside it",
        file=VERIFY,
        old="                if not ((required or not entry.required) and cube.subsumes(entry.cube))\n",
        new="                if not cube.subsumes(entry.cube)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a region that exclusions forbid only together is examined",
        file=VERIFY,
        old=(
            "        if example is None:\n            return\n        self._reached[key] = True\n"
        ),
        new=(
            "        if example is None:\n"
            "            example = cube.choices\n"
            "        self._reached[key] = True\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a forbidden completion is given as the example",
        file=VERIFY,
        old=(
            "            if state is State.SATISFIED:\n"
            "                return None\n"
            "            if state is State.UNDETERMINED:\n"
        ),
        new=(
            "            if state is State.SATISFIED:\n"
            "                continue\n"
            "            if state is State.UNDETERMINED:\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: only the first choice of an axis an exclusion leaves open is tried",
        file=VERIFY,
        old="                for choice in range(self._problem.axes[axis]):\n",
        new="                for choice in range(1):\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: only the first choice of an axis that a key tests is examined",
        file=VERIFY,
        old="            for choice in range(self._problem.axes[resolution.split]):\n",
        new="            for choice in range(1):\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a key is resolved as under a partial activation of a plan",
        file=VERIFY,
        old=(
            "        resolution = resolve(self._index, key, cube.choices, split_mode=True)\n"
            "        if resolution.outcome is Outcome.SPLIT:\n"
        ),
        new=(
            "        resolution = resolve(self._index, key, cube.choices, split_mode=False)\n"
            "        if resolution.outcome is Outcome.SPLIT:\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: the selected definition is not marked as used",
        file=VERIFY,
        old=(
            "        if resolution.definition != NONE:\n"
            "            used[resolution.definition] = True\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: the applied mutators are not marked as used",
        file=VERIFY,
        old=("        for mutator in resolution.mutators:\n            used[mutator] = True\n"),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: the members of a set are not marked as used",
        file=VERIFY,
        old=("        for member in resolution.members:\n            used[member] = True\n"),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: the budget is not enforced",
        file=VERIFY,
        old=(
            "        if self._examined >= self._options.budget:\n"
            "            self._stopped = True\n"
            "            return False\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a budget of zero is no limit",
        file=VERIFY,
        old="        if self._examined >= self._options.budget:\n",
        new="        if 0 < self._options.budget <= self._examined:\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a negative budget is accepted",
        file=VERIFY,
        old=('    if options.budget < 0:\n        raise ValueError("the budget is negative")\n'),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: an exhausted budget is not reported",
        file=VERIFY,
        old="            incomplete=self._stopped,\n",
        new="            incomplete=False,\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: cycles are not searched for",
        file=VERIFY,
        old=("        if not self._stopped:\n            self._search_cycles()\n"),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a key whose walk is finished under one partial activation is skipped under all",
        file=VERIFY,
        old="                    if any(finished.subsumes(cube) for finished in done[key]):\n",
        new="                    if done[key]:\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a cycle in a forbidden region is reported",
        file=VERIFY,
        old=(
            "                        example = self._permitted(cube.choices)\n"
            "                        if example is not None:\n"
        ),
        new=(
            "                        example = self._permitted(cube.choices) or cube.choices\n"
            "                        if example is not None:\n"
        ),
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: one cycle found from two of its keys is two findings",
        file=VERIFY,
        old="    start = keys.index(min(keys))\n",
        new="    start = 0\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: the cycle search splits on the first choice only",
        file=VERIFY,
        old="                        for choice in reversed(range(axes[edges.axis])):\n",
        new="                        for choice in reversed(range(1)):\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: an empty exclusion is accepted",
        file=VERIFY,
        old=(
            "        if not conjunction:\n"
            '            raise ValueError(f"exclusion {at} is empty: it would forbid every activation")\n'
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: bindings of keys out of reach are listed as unused",
        file=VERIFY,
        old=(
            "                    not self._reached[binding.key]\n"
            "                    or self._used[at]\n"
        ),
        new="                    self._used[at]\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a binding whose condition the exclusions forbid is listed as unused",
        file=VERIFY,
        old=(
            "                if self._permitted(tuple(cube)) is not None:\n"
            "                    unused.append(at)\n"
        ),
        new="                unused.append(at)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a weak element is listed as unused",
        file=VERIFY,
        old="                    or binding.kind is Kind.WEAK_ELEMENT\n",
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: the regions of a finding are not counted",
        file=VERIFY,
        old="            self._regions[at] += 1\n",
        new="            self._regions[at] = 1\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a finding is not passed to on_finding",
        file=VERIFY,
        old=(
            "        if self._options.on_finding is not None:\n"
            "            self._options.on_finding(finding)\n"
        ),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a missing key that only optional edges reach is a finding",
        file=VERIFY,
        old=(
            "            if required:\n"
            "                self._report(Issue(IssueKind.MISSING, key, (), NONE, ()), cube, example)\n"
        ),
        new="            self._report(Issue(IssueKind.MISSING, key, (), NONE, ()), cube, example)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: an optional dependency reaches its key as a required one",
        file=VERIFY,
        old="            self._add(dep.key, cube, not dep.optional)\n",
        new="            self._add(dep.key, cube, True)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: an optional root is required",
        file=VERIFY,
        old="            self._add(root.key, empty, not root.optional)\n",
        new="            self._add(root.key, empty, True)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: the fallback of a key that only optional edges reach is required",
        file=VERIFY,
        old="        for dep in dependencies(self._index, key, resolution, required):\n",
        new="        for dep in dependencies(self._index, key, resolution, True):\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: weak references are no edges of the cycle search",
        file=VERIFY,
        old=("            if reached:\n                edges.append(binding.target)\n"),
        new="",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a weak reference is followed although its target is not reached",
        file=VERIFY,
        old=("            if reached:\n                edges.append(binding.target)\n"),
        new="            edges.append(binding.target)\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: a weak reference whose target is reached under some completions only is not followed",
        file=VERIFY,
        old="        return False if refine == NONE else _Refine(refine)\n",
        new="        return False\n",
        tests=SOLVER_TESTS,
    ),
    Mutant(
        name="verify: weak references are left out of the components that can hold a cycle",
        file=VERIFY,
        old="            strong + weak\n",
        new="            strong\n",
        tests=SOLVER_TESTS,
    ),
)


CLI_MUTANTS: Final = (
    # ---- the command-line parser (the corpus of the upstream parser) ----
    Mutant(
        name="cli: a lone colon starts a role",
        file=CLI_PARSER,
        old="    if len(arg) > 1 and arg.startswith(_ROLE_PREFIX):\n",
        new="    if arg.startswith(_ROLE_PREFIX):\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: the name of a role keeps its colon",
        file=CLI_PARSER,
        old="        return arg[1:]\n",
        new="        return arg\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: a role name is not recognised after --",
        file=CLI_PARSER,
        old=(
            "    sections: list[_Section] = []\n"
            "    for arg in args:\n"
            "        role = _role_id(arg)\n"
        ),
        new=(
            "    sections: list[_Section] = []\n"
            "    quoted = False\n"
            "    for arg in args:\n"
            "        quoted = quoted or arg == _LONG_PREFIX\n"
            "        role = None if quoted else _role_id(arg)\n"
        ),
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: -- is a flag without a name",
        file=CLI_PARSER,
        old=(
            "        elif arg == _LONG_PREFIX:\n"
            "            close_flag()\n"
            "            dont_parse = True\n"
        ),
        new="",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: a value splits at its last =",
        file=CLI_PARSER,
        old="            name, separator, value = arg[len(_LONG_PREFIX) :].partition(_VALUE_SEPARATOR)\n",
        new=(
            "            name, separator, value = arg[len(_LONG_PREFIX) :].rpartition(_VALUE_SEPARATOR)\n"
            "            name = name if separator else value\n"
        ),
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: a single dash splits at = too",
        file=CLI_PARSER,
        old=("            close_flag()\n            open_flag = arg[len(_SHORT_PREFIX) :]\n"),
        new=(
            "            close_flag()\n"
            "            name, separator, value = arg[len(_SHORT_PREFIX) :].partition(_VALUE_SEPARATOR)\n"
            "            if separator:\n"
            "                values.append(RawValue(name, value))\n"
            "            else:\n"
            "                open_flag = name\n"
        ),
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: an argument after a flag stays a free argument",
        file=CLI_PARSER,
        old=(
            "        elif open_flag is not None:\n"
            "            values.append(RawValue(open_flag, arg))\n"
            "            open_flag = None\n"
        ),
        new="",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: a flag before a value is lost",
        file=CLI_PARSER,
        old=("        elif arg.startswith(_LONG_PREFIX):\n            close_flag()\n"),
        new=("        elif arg.startswith(_LONG_PREFIX):\n            open_flag = None\n"),
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: a flag at the end is lost",
        file=CLI_PARSER,
        old=("    close_flag()\n    return EntrypointArgs(\n"),
        new="    return EntrypointArgs(\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: options are still parsed after --",
        file=CLI_PARSER,
        old=("            close_flag()\n            dont_parse = True\n"),
        new="            close_flag()\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: a role named twice is accepted",
        file=CLI_PARSER,
        old="    duplicated = tuple(sorted(role for role, count in counts.items() if count > 1))\n",
        new="    duplicated = tuple(sorted(role for role, count in counts.items() if count > 2))\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: duplicated roles are reported in the order of the command line",
        file=CLI_PARSER,
        old="    duplicated = tuple(sorted(role for role, count in counts.items() if count > 1))\n",
        new="    duplicated = tuple(role for role, count in counts.items() if count > 1)\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: the arguments of a role include the name of the next",
        file=CLI_PARSER,
        old=("        if role is not None:\n            sections.append(_Section(role, []))\n"),
        new=(
            "        if role is not None:\n"
            "            if sections:\n"
            "                sections[-1].args.append(arg)\n"
            "            sections.append(_Section(role, []))\n"
        ),
        tests=CLI_TESTS,
    ),
    Mutant(
        name="cli: the arguments as they were given are not kept",
        file=CLI_PARSER,
        old="        raw=tuple(args), flags=tuple(flags), values=tuple(values), free_args=tuple(free_args)\n",
        new="        raw=(), flags=tuple(flags), values=tuple(values), free_args=tuple(free_args)\n",
        tests=CLI_TESTS,
    ),
    # ---- the help (the texts of the upstream formatter) ----
    Mutant(
        name="help: the long name of a flag has two dashes",
        file=CLI_FORMAT,
        old=('        if arg.takes_value:\n            prefix = "--"\n'),
        new='        prefix = "--"\n',
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: empty lines are not indented",
        file=CLI_FORMAT,
        old='    return "\\n".join(pad + line for line in text.split("\\n"))\n',
        new='    return "\\n".join(pad + line if line else line for line in text.split("\\n"))\n',
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: documentation is not trimmed",
        file=CLI_FORMAT,
        old="        parts.append(_shift(_trim(doc), doc_shift))\n",
        new="        parts.append(_shift(doc, doc_shift))\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: notes are not trimmed",
        file=CLI_FORMAT,
        old="        parts.append(_shift(_trim(notes), doc_shift))\n",
        new="        parts.append(_shift(notes, doc_shift))\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: only spaces are trimmed",
        file=CLI_FORMAT,
        old="    return text.strip(_JAVA_TRIM_CHARS)\n",
        new='    return text.strip(" ")\n',
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: all white space of Unicode is trimmed",
        file=CLI_FORMAT,
        old="    return text.strip(_JAVA_TRIM_CHARS)\n",
        new="    return text.strip()\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: an empty documentation is a paragraph",
        file=CLI_FORMAT,
        old=("    if doc:\n        parts.append(_shift(_trim(doc), doc_shift))\n"),
        new=("    if doc is not None:\n        parts.append(_shift(_trim(doc), doc_shift))\n"),
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: a role that takes free arguments does not say so",
        file=CLI_FORMAT,
        old=(
            "    if role.free_args_allowed:\n"
            '        out += _paint(" <args>", colors, _ANSI_MAGENTA)\n'
        ),
        new="",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: a role without options says that it has options",
        file=CLI_FORMAT,
        old=(
            "    if not role.parser.is_empty():\n"
            '        out += _paint(" [options]", colors, _ANSI_YELLOW)\n'
        ),
        new='    out += _paint(" [options]", colors, _ANSI_YELLOW)\n',
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: the long name comes before the short one",
        file=CLI_FORMAT,
        old='        usage = _format_info(True, arg, colors) + ", " + usage\n',
        new='        usage = usage + ", " + _format_info(True, arg, colors)\n',
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: the short form of a value uses =",
        file=CLI_FORMAT,
        old='    return base + (" " if short else "=") + arg.value_doc\n',
        new='    return base + "=" + arg.value_doc\n',
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: the documentation of an option is not indented",
        file=CLI_FORMAT,
        old='    return usage + "\\n" + _OPTION_DOC_INDENT + arg.doc\n',
        new='    return usage + "\\n" + arg.doc\n',
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: roles are separated by an empty line more",
        file=CLI_FORMAT,
        old='    return out + "\\n".join(_format_role_help(d, colors) for d in schema.descriptors)\n',
        new='    return out + "\\n\\n".join(_format_role_help(d, colors) for d in schema.descriptors)\n',
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: colors are written when they are off",
        file=CLI_FORMAT,
        old=("    if not colors:\n        return text\n"),
        new="",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="help: a color is not reset",
        file=CLI_FORMAT,
        old='    return "".join(codes) + text + _ANSI_RESET\n',
        new='    return "".join(codes) + text\n',
        tests=CLI_TESTS,
    ),
    # ---- declared options ----
    Mutant(
        name="options: an empty short name is a name",
        file=CLI_ARG_DEF,
        old=('        if self.short == "":\n            object.__setattr__(self, "short", None)\n'),
        new="",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: the short name of an option does not match",
        file=CLI_ARG_DEF,
        old="        return name == self.long or (self.short is not None and name == self.short)\n",
        new="        return name == self.long\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: an option without a name is accepted",
        file=CLI_ARG_DEF,
        old=(
            '        if self.long == "":\n            problems.append("an option needs a name")\n'
        ),
        new="",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: a name given with dashes is accepted",
        file=CLI_ARG_DEF,
        old='    if name.startswith("-"):\n',
        new="    if False:\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: a name with = or a space is accepted",
        file=CLI_ARG_DEF,
        old="    if any(ch in _FORBIDDEN_IN_NAME for ch in name):\n",
        new="    if False:\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: a short name equal to the long one is accepted",
        file=CLI_ARG_DEF,
        old="        if self.short is not None and self.short == self.long:\n",
        new="        if False:\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: the names of a flag are rendered with two dashes",
        file=CLI_ARG_DEF,
        old='        long = ("--" if self.takes_value else "-") + self.long\n',
        new='        long = "--" + self.long\n',
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: a name declared twice is accepted",
        file=CLI_PARSER_DEF,
        old="                    if name is not None and other.matches(name):\n",
        new="                    if False:\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: an unknown flag is accepted",
        file=CLI_PARSER_DEF,
        old=(
            "            if found is None:\n"
            '                problems.append(f"unknown option {quote(f.name)}")\n'
        ),
        new=("            if found is None:\n                pass\n"),
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: an unknown value is accepted",
        file=CLI_PARSER_DEF,
        old=(
            "            if found is None:\n"
            '                problems.append(f"unknown option {quote(v.name)}")\n'
        ),
        new=("            if found is None:\n                pass\n"),
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: an option that needs a value may come without",
        file=CLI_PARSER_DEF,
        old=(
            "            elif found.takes_value:\n"
            '                problems.append(f"the option {found} needs a value")\n'
        ),
        new="",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: a flag may be given a value",
        file=CLI_PARSER_DEF,
        old="            elif not found.takes_value:\n",
        new="            elif False:\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: free arguments are accepted everywhere",
        file=CLI_PARSER_DEF,
        old="        if args.free_args and not free_args_allowed:\n",
        new="        if False:\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: find_value returns the last value",
        file=CLI_ARGS,
        old="        return next((v for v in self.values if parameter.matches(v.name)), None)\n",
        new="        return next((v for v in reversed(self.values) if parameter.matches(v.name)), None)\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="options: has_flag finds an option that was given with a value",
        file=CLI_ARGS,
        old="        return any(parameter.matches(f.name) for f in self.flags)\n",
        new="        return any(parameter.matches(f.name) for f in (*self.flags, *self.values))\n",
        tests=CLI_TESTS,
    ),
    # ---- quoting in messages ----
    Mutant(
        name="quote: DEL is written as it is",
        file=CLI_QUOTE,
        old="        elif code < _SPACE or code == _DELETE:\n",
        new="        elif code < _SPACE:\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="quote: a control character of C1 is written as it is",
        file=CLI_QUOTE,
        old="        elif _ASCII_END <= code < _C1_END:\n",
        new="        elif False:\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="quote: a byte that is not UTF-8 is written as a surrogate",
        file=CLI_QUOTE,
        old="        elif _SURROGATE_ESCAPE_FIRST <= code <= _SURROGATE_ESCAPE_LAST:\n",
        new="        elif False:\n",
        tests=CLI_TESTS,
    ),
    Mutant(
        name="quote: a quote inside the text is not escaped",
        file=CLI_QUOTE,
        old="    '\"': '\\\\\"',\n",
        new="",
        tests=CLI_TESTS,
    ),
)


DEFINITION_MUTANTS: Final = (
    # ---- keys (spec-api, keys) ----
    Mutant(
        name="key: typing.List[X] and list[X] are two keys",
        file=KEYS,
        old="    if normalised == arguments and not _is_spelled_with_typing(form, origin):\n",
        new="    if normalised == arguments:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: an alias of typing without arguments is not replaced by its class",
        file=KEYS,
        old=(
            "        # an alias of typing without arguments, such as typing.List\n"
            "        return origin\n"
        ),
        new=(
            "        # an alias of typing without arguments, such as typing.List\n"
            "        return form\n"
        ),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: a type with two Ids is accepted",
        file=KEYS,
        old="            if len(ids) > 1 or (ids and name is not None):\n",
        new="            if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: Any is accepted as a key",
        file=KEYS,
        old=("    if form is Any:\n        raise _Refused("),
        new=("    if False:\n        raise _Refused("),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: object is accepted as a key",
        file=KEYS,
        old="    if form is object:\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: a union is accepted as a key",
        file=KEYS,
        old=("    if is_union(form):\n        raise _Refused(\n"),
        new=("    if False:\n        raise _Refused(\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: an empty name is accepted",
        file=KEYS,
        old='        if name == "":\n',
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: a name given together with an Id is accepted",
        file=KEYS,
        old=("        if id_name is not None:\n            if name is not None:\n"),
        new=("        if id_name is not None:\n            if False:\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: an Id on a type argument is accepted",
        file=KEYS,
        old="        if any(isinstance(item, Id) for item in metadata):\n",
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: metadata on a type argument is part of the key",
        file=KEYS,
        old="        return _normalise_argument(base, expanding)\n",
        new="        return argument\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: an alias declared with type does not stand for its value",
        file=KEYS,
        old=(
            "        elif isinstance(form, TypeAliasType):\n"
            "            form, expanding = _expand(form, expanding)\n"
        ),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: a type variable is accepted as a type argument",
        file=KEYS,
        old="    if isinstance(argument, TypeVar | ParamSpec | TypeVarTuple):\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: a forward reference is accepted as a type argument",
        file=KEYS,
        old=(
            "    if isinstance(argument, str | typing.ForwardRef):\n"
            '        raise _Refused(f"the forward reference'
        ),
        new=('    if False:\n        raise _Refused(f"the forward reference'),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: an applied generic type alias is accepted as a type argument",
        file=KEYS,
        old=(
            "    if isinstance(origin, TypeAliasType):\n        raise _refused_application(form)\n"
        ),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: an alias inside a type argument is not expanded",
        file=KEYS,
        old=(
            "    if isinstance(argument, TypeAliasType):\n"
            "        return _normalise_argument(*_expand(argument, expanding))\n"
        ),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: a name that is not a string is accepted",
        file=KEYS,
        old="        if name is not None and not _is_text(name):\n",
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: the name is left out of the rendered key",
        file=KEYS,
        old='        return rendered if self.name is None else f"{rendered}@{self.name}"\n',
        new="        return rendered\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: X | None is not split into X and optional",
        file=KEYS,
        old="    if not (is_union(base) and types.NoneType in typing.get_args(base)):\n",
        new="    if True:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: a union of several types besides None is an optional parameter",
        file=KEYS,
        old="    if len(members) != 1:\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="key: an optional parameter loses its Id",
        file=KEYS,
        old=(
            "    if not metadata:\n"
            "        return members[0], True\n"
            "    annotated: Any = Annotated\n"
            "    return annotated[(members[0], *metadata)], True\n"
        ),
        new="    return members[0], True\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="error: a pickled error loses its attributes",
        file=KEYS,
        old="        return (_restore, (type(self), self.args, dict(vars(self))))\n",
        new="        return (_restore, (type(self), self.args, {}))\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="error: several problems are rendered without their count",
        file=KEYS,
        old=("        if len(self.problems) == 1:\n            return head + self.problems[0]\n"),
        new=("        if True:\n            return head + self.problems[0]\n"),
        tests=DEFINITION_TESTS,
    ),
    # ---- roots and the input of planning ----
    Mutant(
        name="roots: a root given twice is two roots",
        file=ROOTS,
        old='        object.__setattr__(self, "keys", tuple(dict.fromkeys(self.keys)))\n',
        new='        object.__setattr__(self, "keys", tuple(self.keys))\n',
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="roots: everything together with keys is accepted",
        file=ROOTS,
        old="        if self.is_everything and self.keys:\n",
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="roots: everything does not absorb the given keys",
        file=ROOTS,
        old=(
            "        if self.is_everything or other.is_everything:\n"
            "            return Roots.everything()\n"
        ),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="input: a module is accepted where a sequence of modules belongs",
        file=PLANNER_INPUT,
        old='        if isinstance(modules, Module) or callable(getattr(modules, "freeze", None)):\n',
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="input: without roots nothing is a root",
        file=PLANNER_INPUT,
        old='        object.__setattr__(self, "roots", Roots.everything() if roots is None else roots)\n',
        new='        object.__setattr__(self, "roots", Roots.empty() if roots is None else roots)\n',
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="input: with_modules replaces the modules",
        file=PLANNER_INPUT,
        old="        return PlannerInput([self.module, *more], self.roots, self.activation)\n",
        new="        return PlannerInput([*more], self.roots, self.activation)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="input: with_roots drops the activation",
        file=PLANNER_INPUT,
        old="        return PlannerInput([self.module], roots, self.activation)\n",
        new="        return PlannerInput([self.module], roots, None)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="input: with_activation drops the roots",
        file=PLANNER_INPUT,
        old="        return PlannerInput([self.module], self.roots, activation)\n",
        new="        return PlannerInput([self.module], None, activation)\n",
        tests=DEFINITION_TESTS,
    ),
    # ---- axes and activations ----
    Mutant(
        name="axis: a value that is not a choice is accepted",
        file=AXIS,
        old=(
            '            problems.append(f"{choice!r} is not a choice: a choice is a member of an axis")\n'
            "            continue\n"
        ),
        new="            continue\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: two choices of one axis in a condition are accepted",
        file=AXIS,
        old=("        first = by_axis.setdefault(axis, choice)\n        if first is not choice:\n"),
        new=("        first = by_axis.setdefault(axis, choice)\n        if False:\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: the declaration of an axis is not checked where the axis is used",
        file=AXIS,
        old=("        if axis not in by_axis:\n            problems.extend(axis_problems(axis))\n"),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: an axis without choices is accepted",
        file=AXIS,
        old="    if not members:\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: an axis that mixes in a data type is accepted",
        file=AXIS,
        old="    if axis.__eq__ is not object.__eq__ or axis.__hash__ is not enum.Enum.__hash__:\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: members with equal values are accepted",
        file=AXIS,
        old="    if aliases:\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: choices whose names differ in case only are accepted",
        file=AXIS,
        old=(
            "        first = by_choice_name.setdefault(member.choice_name, member)\n"
            "        if first is not member:\n"
        ),
        new=(
            "        first = by_choice_name.setdefault(member.choice_name, member)\n"
            "        if False:\n"
        ),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: a reserved character in the name of an axis is accepted",
        file=AXIS,
        old="    if any(character in name for character in _RESERVED_IN_AXIS_NAME):\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: the name of an axis keeps its case",
        file=AXIS,
        old="        return cls.__name__.lower()\n",
        new="        return cls.__name__\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: the name of a choice keeps its case",
        file=AXIS,
        old="        return self.name.lower()\n",
        new="        return self.name\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: with_choices keeps the earlier choice of the axis",
        file=AXIS,
        old="        kept = [choice for choice in self.choices if type(choice) not in replaced]\n",
        new="        kept = list(self.choices)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: choice_of accepts a faulty axis",
        file=AXIS,
        old=("        problems = axis_problems(axis)\n        if problems:\n"),
        new=("        problems = axis_problems(axis)\n        if False:\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="axis: an activation without choices is rendered as an empty text",
        file=AXIS,
        old='        return choices_string(self.choices) if self.choices else "(empty)"\n',
        new="        return choices_string(self.choices)\n",
        tests=DEFINITION_TESTS,
    ),
    # ---- functoids (spec-api, parameter rules) ----
    Mutant(
        name="functoid: *args and **kwargs are parameters",
        file=FUNCTOID,
        old="    parameters = [parameter for parameter in shape.parameters if parameter.kind not in _VARIADIC]\n",
        new="    parameters = list(shape.parameters)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: a parameter with a default is not optional",
        file=FUNCTOID,
        old="        optional=optional_by_type or has_default,\n",
        new="        optional=optional_by_type,\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: a parameter of type X | None is not optional",
        file=FUNCTOID,
        old="        optional=optional_by_type or has_default,\n",
        new="        optional=has_default,\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: positional-only parameters are passed by name",
        file=FUNCTOID,
        old=(
            "    form, optional_by_type = split_optional(annotation)\n"
            "    has_default = parameter.default is not inspect.Parameter.empty\n"
            "    positional = parameter.kind is inspect.Parameter.POSITIONAL_ONLY\n"
        ),
        new=(
            "    form, optional_by_type = split_optional(annotation)\n"
            "    has_default = parameter.default is not inspect.Parameter.empty\n"
            "    positional = False\n"
        ),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: a generator function is accepted as a plain function",
        file=FUNCTOID,
        old="    if callable_kind(fn) in _GENERATORS:\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: of_generator accepts a function that is no generator",
        file=FUNCTOID,
        old="        if callable_kind(fn) not in _GENERATORS:\n",
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: an abstract class is accepted",
        file=FUNCTOID,
        old="    if inspect.isabstract(cls) or getattr(cls, _PROTOCOL_MARK, False) is True:\n",
        new="    if getattr(cls, _PROTOCOL_MARK, False) is True:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: a protocol is accepted",
        file=FUNCTOID,
        old="    if inspect.isabstract(cls) or getattr(cls, _PROTOCOL_MARK, False) is True:\n",
        new="    if inspect.isabstract(cls):\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: a coroutine from a function that is not declared with async def is passed on",
        file=FUNCTOID,
        old=(
            "        if inspect.iscoroutine(result):\n"
            "            result.close()\n"
            "            raise DefinitionError(\n"
        ),
        new=("        if False:\n            result.close()\n            raise DefinitionError(\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: the receiver of a constructor is a parameter",
        file=FUNCTOID,
        old=(
            "    if parameters and parameters[0].kind is not inspect.Parameter.VAR_POSITIONAL:\n"
            "        return parameters[1:]\n"
        ),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: a class is read through __new__ although it has an __init__",
        file=FUNCTOID,
        old="    for constructor in (getattr(type(cls), _CALL), init, new):\n",
        new="    for constructor in (getattr(type(cls), _CALL), new, init):\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: the __call__ of a metaclass that passes everything on hides the constructor",
        file=FUNCTOID,
        old="            if constructor is init or constructor is new or not passes_everything_on:\n",
        new="            if True:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: what a partial has bound is still a parameter",
        file=FUNCTOID,
        old=(
            "        if parameter.name not in bound.arguments:\n"
            "            remaining.append(parameter)\n"
        ),
        new=("        if True:\n            remaining.append(parameter)\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: a parameter without an annotation is left out",
        file=FUNCTOID,
        old=(
            "            problems.append(\n"
            '                f"{where} has no annotation, so it is not known which component it receives"\n'
            "            )\n"
        ),
        new="            pass\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: the first parameter of a modification is a dependency of its annotation",
        file=FUNCTOID,
        old=(
            "        params.append(_component_param(parameters[0], component))\n"
            "        parameters = parameters[1:]\n"
        ),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: dependencies are listed once per parameter",
        file=FUNCTOID,
        old="        return tuple(dict.fromkeys(param.key for param in self.params))\n",
        new="        return tuple(param.key for param in self.params)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: map does not apply its function",
        file=FUNCTOID,
        old="                lambda args, kwargs: fn(invoke(args, kwargs)),\n",
        new="                lambda args, kwargs: typing.cast(U, invoke(args, kwargs)),\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: map gives a synchronous functoid of an asynchronous one",
        file=FUNCTOID,
        old=(
            "        return Functoid(self.params, self.name, True, self._described, None, mapped)\n"
            "\n"
            "    def map_async"
        ),
        new=(
            "        return Functoid(self.params, self.name, False, self._described, None, mapped)\n"
            "\n"
            "    def map_async"
        ),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: an added dependency can be annotated like a parameter",
        file=FUNCTOID,
        old="        if found[0].passing is Passing.NOT_PASSED:\n",
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: annotate_arg names every parameter",
        file=FUNCTOID,
        old="        return replace(self, params=tuple(renamed if p is found[0] else p for p in self.params))\n",
        new=(
            "        return replace(\n"
            "            self, params=tuple(replace(p, key=p.key.named(name)) for p in self.params)\n"
            "        )\n"
        ),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: a key added twice is two dependencies",
        file=FUNCTOID,
        old=("            if key in added:\n                continue\n"),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: added dependencies that render alike share a name",
        file=FUNCTOID,
        old=(
            "            while name in names:\n"
            "                ordinal += 1\n"
            '                name = f"{rendered}#{ordinal}"\n'
        ),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: an added dependency is passed to the function",
        file=FUNCTOID,
        old=(
            "            elif param.passing is Passing.KEYWORD:\n"
            "                kwargs[param.name] = value\n"
        ),
        new=("            else:\n                kwargs[param.name] = value\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: an absent optional parameter receives None instead of its default",
        file=FUNCTOID,
        old=(
            "                if param.passing is Passing.KEYWORD and param.has_default:\n"
            "                    continue\n"
            "                value = param.default\n"
        ),
        new="                value = None\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: an absent positional parameter is left out",
        file=FUNCTOID,
        old="                if param.passing is Passing.KEYWORD and param.has_default:\n",
        new="                if param.has_default:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: a named logger is a candidate for automatic injection",
        file=FUNCTOID,
        old="        return self.key.tpe is logging.Logger and self.key.name is None\n",
        new="        return self.key.tpe is logging.Logger\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="functoid: an optional parameter is rendered like a required one",
        file=FUNCTOID,
        old='                rendered.append(f"{param.key}?" if param.optional else str(param.key))\n',
        new="                rendered.append(str(param.key))\n",
        tests=DEFINITION_TESTS,
    ),
    # ---- lifecycles ----
    Mutant(
        name="resource: the release of a lifecycle is dropped",
        file=LIFECYCLE,
        old="        return Acquired(value, run, None)\n",
        new="        return Acquired(value, None, None)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="resource: an asynchronous release is dropped",
        file=LIFECYCLE,
        old="            return Acquired(value, None, lambda: release_async(value))\n",
        new="            return Acquired(value, None, None)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="resource: a release function that cannot take the component is accepted",
        file=LIFECYCLE,
        old="    _require_one_argument(release)\n",
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="resource: an awaitable from a release that is not declared with async def is dropped silently",
        file=LIFECYCLE,
        old="            if inspect.isawaitable(result):\n",
        new="            if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="resource: a lifecycle whose release alone is asynchronous is synchronous",
        file=LIFECYCLE,
        old="            functoid.is_async or callable_kind(release) is CallableKind.COROUTINE,\n",
        new="            functoid.is_async,\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="resource: a context manager is not exited",
        file=LIFECYCLE,
        old="        manager.__exit__(None, None, None)\n",
        new="        pass\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="resource: an async context manager is not exited",
        file=LIFECYCLE,
        old="        await manager.__aexit__(None, None, None)\n",
        new="        pass\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="resource: the component of a context manager is the manager",
        file=LIFECYCLE,
        old="    value = manager.__enter__()\n",
        new=("    manager.__enter__()\n    value = typing.cast(R, manager)\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="resource: a generator is not resumed when its resource is released",
        file=LIFECYCLE,
        old=("                next(running)\n            except StopIteration:\n"),
        new=("                return\n            except StopIteration:\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="resource: a generator that yields twice is accepted",
        file=LIFECYCLE,
        old=(
            "            running.close()\n"
            "            raise DistageError(\n"
            '                f"the generator {name} yielded twice: it must finish after the component is released"\n'
            "            )\n"
        ),
        new="            running.close()\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="resource: an async generator that yields twice is accepted",
        file=LIFECYCLE,
        old=(
            "            await running.aclose()\n"
            "            raise DistageError(\n"
            '                f"the generator {name} yielded twice: it must finish after the component is released"\n'
            "            )\n"
        ),
        new="            await running.aclose()\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="resource: a factory has something to release",
        file=LIFECYCLE,
        old="        return Lifecycle(functoid.map(_nothing_to_release), functoid.is_async)\n",
        new="        return Lifecycle(functoid.map(lambda value: Acquired(value, lambda: None, None)), functoid.is_async)\n",
        tests=DEFINITION_TESTS,
    ),
    # ---- bindings and modules ----
    Mutant(
        name="module: a definition included twice is two bindings",
        file=BINDINGS,
        old="        unique = tuple(dict.fromkeys(self.bindings))\n",
        new="        unique = tuple(self.bindings)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: overridden_by keeps what it overrides",
        file=BINDINGS,
        old="            or binding.key not in replaced\n",
        new="            or True\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: overridden_by drops the elements and modifications of an overridden key",
        file=BINDINGS,
        old=(
            "            if binding in kept_anyway\n"
            "            or binding.kind not in (BindingKind.MAKE, BindingKind.SET)\n"
        ),
        new="            if binding in kept_anyway\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: overridden_by moves a binding that both modules have",
        file=BINDINGS,
        old=(
            "            if binding in kept_anyway\n"
            "            or binding.kind not in (BindingKind.MAKE, BindingKind.SET)\n"
        ),
        new="            if binding.kind not in (BindingKind.MAKE, BindingKind.SET)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: an element or a modification overrides the definitions of its key",
        file=BINDINGS,
        old=(
            "            for binding in overriding\n"
            "            if binding.kind in (BindingKind.MAKE, BindingKind.SET)\n"
        ),
        new="            for binding in overriding\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: the bindings of the overriding module come first",
        file=BINDINGS,
        old="        return Module((*kept, *overriding))\n",
        new="        return Module((*overriding, *kept))\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: a key bound as a set and as a single component is accepted",
        file=BINDINGS,
        old="        if key in single:\n",
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: a modification of a set is accepted",
        file=BINDINGS,
        old="        if key in modified:\n",
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: a weak reference that is not an element of a set is accepted",
        file=BINDINGS,
        old="        if weak and binding.kind is not BindingKind.ELEMENT:\n",
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: the conditions of the bindings are not checked",
        file=BINDINGS,
        old="        problems.extend(_located(binding, problem) for problem in choices_problems(tags))\n",
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: a class is accepted where a module belongs",
        file=BINDINGS,
        old='    if isinstance(part, type) or not callable(getattr(part, "freeze", None)):\n',
        new='    if not callable(getattr(part, "freeze", None)):\n',
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: a builder that freezes to something else than a module is accepted",
        file=BINDINGS,
        old="    if not isinstance(frozen, Module):\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: keys lists the keys of elements and modifications too",
        file=BINDINGS,
        old=(
            "                for binding in self.bindings\n"
            "                if binding.kind in (BindingKind.MAKE, BindingKind.SET)\n"
        ),
        new="                for binding in self.bindings\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="module: the axes of subcontexts are not listed",
        file=BINDINGS,
        old=(
            "            if isinstance(binding.implementation, SubcontextImpl):\n"
            "                for axis in binding.implementation.module.axes():\n"
            "                    axes.setdefault(axis)\n"
        ),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="binding: the tags are the set that the caller keeps",
        file=BINDINGS,
        old='        object.__setattr__(self, "tags", frozenset(self.tags))\n',
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="binding: the annotations are the list that the caller keeps",
        file=BINDINGS,
        old='        object.__setattr__(self, "annotations", tuple(self.annotations))\n',
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="binding: the local keys of a subcontext are the list that the caller keeps",
        file=BINDINGS,
        old='        object.__setattr__(self, "local_keys", tuple(self.local_keys))\n',
        new="        pass\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="binding: a weak reference is rendered as a reference",
        file=BINDINGS,
        old='            return f"weak ref {target}" if weak else f"ref {target}"\n',
        new='            return f"ref {target}"\n',
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="binding: the condition is left out of the rendered binding",
        file=BINDINGS,
        old=(
            "        if self.tags:\n"
            '            parts.append("{" + choices_string(self.tags) + "}")\n'
        ),
        new="",
        tests=DEFINITION_TESTS,
    ),
    # ---- the DSL ----
    Mutant(
        name="dsl: an alias loses the condition of its binding",
        file=DSL,
        old="            Binding(alias.key, BindingKind.MAKE, tags, RefImpl(self.key, False), alias.origin, ())\n",
        new=(
            "            Binding(\n"
            "                alias.key, BindingKind.MAKE, frozenset(), RefImpl(self.key, False), alias.origin, ()\n"
            "            )\n"
        ),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: an alias carries the annotations of its binding",
        file=DSL,
        old="            Binding(alias.key, BindingKind.MAKE, tags, RefImpl(self.key, False), alias.origin, ())\n",
        new=(
            "            Binding(\n"
            "                alias.key,\n"
            "                BindingKind.MAKE,\n"
            "                tags,\n"
            "                RefImpl(self.key, False),\n"
            "                alias.origin,\n"
            "                tuple(self.annotations),\n"
            "            )\n"
        ),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: an alias has the position of its binding",
        file=DSL,
        old="            Binding(alias.key, BindingKind.MAKE, tags, RefImpl(self.key, False), alias.origin, ())\n",
        new="            Binding(alias.key, BindingKind.MAKE, tags, RefImpl(self.key, False), self.origin, ())\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: the annotations of a definition are dropped",
        file=DSL,
        old="            self.key, BindingKind.MAKE, tags, implementation, self.origin, tuple(self.annotations)\n",
        new="            self.key, BindingKind.MAKE, tags, implementation, self.origin, ()\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: an alias equal to its key is accepted",
        file=DSL,
        old="            if alias.key == key:\n",
        new="            if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: an alias given twice is accepted",
        file=DSL,
        old="            if alias.key in seen:\n",
        new="            if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: a refused alias stays in the definition",
        file=DSL,
        old=(
            "        except DefinitionError:\n"
            "            definition.aliases.pop()\n"
            "            raise\n"
        ),
        new=("        except DefinitionError:\n            raise\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: named() does not look at the aliases",
        file=DSL,
        old="        definition.check_aliases(named)\n",
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: a key that has a name is named again",
        file=DSL,
        old=('    if key.name is not None:\n        raise _error(f"the key has the name'),
        new=('    if False:\n        raise _error(f"the key has the name'),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: a key given together with a name is accepted",
        file=DSL,
        old=(
            "        if name is not None:\n"
            "            raise _error(\n"
            '                f"the key {tpe} is given together'
        ),
        new=(
            "        if False:\n"
            "            raise _error(\n"
            '                f"the key {tpe} is given together'
        ),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: a second choice of one axis is accepted in a condition",
        file=DSL,
        old=(
            "    if problems:\n"
            "        raise DefinitionError(problems, origin=Origin.of_caller(), key=key)\n"
        ),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: tagged() replaces the condition",
        file=DSL,
        old="    tags.extend(choice for choice in dict.fromkeys(choices) if choice not in tags)\n",
        new="    tags[:] = dict.fromkeys(choices)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: type() accepts what is not a class",
        file=DSL,
        old="    if not isinstance(cls, type) and not isinstance(typing.get_origin(cls), type):\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: functoid() accepts what is not a functoid",
        file=DSL,
        old="    if not isinstance(functoid, Functoid):\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: from_resource() accepts what is not a lifecycle",
        file=DSL,
        old="    if not isinstance(resource, Lifecycle):\n",
        new="    if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: the steps of a definition are accepted in any order",
        file=DSL,
        old=("        if self.stage is stage:\n            return\n"),
        new=("        if True:\n            return\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: a binding that refers to its own key is accepted",
        file=DSL,
        old="        if target == definition.key:\n",
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: an error of a callable does not name the binding",
        file=DSL,
        old="        raise DefinitionError(error.problems, origin=error.origin, key=key) from None\n",
        new="        raise\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: named() after an element of a set is accepted",
        file=DSL,
        old=("        if definition.elements:\n            raise _error(\n"),
        new=("        if False:\n            raise _error(\n"),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: named() on a set keeps the declaration of the unnamed set",
        file=DSL,
        old=(
            "        definition.key = _named(definition.key, name)\n"
            "        definition.declaration = None\n"
        ),
        new="        definition.key = _named(definition.key, name)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: tagged() on a set keeps the binding that the element had",
        file=DSL,
        old=("        _tag(last.tags, choices, definition.key)\n        last.built = None\n"),
        new="        _tag(last.tags, choices, definition.key)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: tagged() on a set tags its first element",
        file=DSL,
        old="        last = definition.elements[-1]\n",
        new="        last = definition.elements[0]\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: a weak element is a plain reference",
        file=DSL,
        old="        return self._add(RefImpl(target, True))\n",
        new="        return self._add(RefImpl(target, False))\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: a set is declared only when it has an element",
        file=DSL,
        old="        built: list[Binding] = [self.declaration]\n",
        new="        built: list[Binding] = [self.declaration] if self.elements else []\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: freezing twice gives new bindings for the elements of a set",
        file=DSL,
        old="            if element.built is None:\n",
        new="            if True:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: the name of the element type is not the name of the set",
        file=DSL,
        old="        key = key_of(applied(set, element.tpe), element.name)\n",
        new="        key = key_of(applied(set, element.tpe), None)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: a functoid whose first parameter is an added dependency modifies",
        file=DSL,
        old="            if not functoid.params or functoid.params[0].passing is Passing.NOT_PASSED:\n",
        new="            if not functoid.params:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: by() twice is accepted",
        file=DSL,
        old=(
            "        if self.built is not None:\n"
            '            raise _error(f"{method}() on a finished definition: it has its function", self.key)\n'
        ),
        new=(
            "        if False:\n"
            '            raise _error(f"{method}() on a finished definition: it has its function", self.key)\n'
        ),
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: with_submodule() twice is accepted",
        file=DSL,
        old="        if definition.module is not None:\n",
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: a local dependency given twice is accepted",
        file=DSL,
        old="        if key in definition.local_keys:\n",
        new="        if False:\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: what a run of a named subcontext produces is named too",
        file=DSL,
        old="        result = key_of(produced.tpe)\n",
        new="        result = key_of(produced.tpe, produced.name)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: a subcontext without a name loses the name of its key",
        file=DSL,
        old="        key = key_of(applied(Subcontext, produced.tpe), produced.name)\n",
        new="        key = key_of(applied(Subcontext, produced.tpe), None)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: an unfinished definition is left out silently",
        file=DSL,
        old=(
            "        if unfinished:\n"
            "            raise DefinitionError(unfinished, origin=None, key=None)\n"
        ),
        new="",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="dsl: include() keeps a builder and freezes it later",
        file=DSL,
        old=(
            "            if isinstance(entry, Module):\n"
            "                bindings.extend(entry.bindings)\n"
            "                continue\n"
        ),
        new=("            if isinstance(entry, Module):\n                continue\n"),
        tests=DEFINITION_TESTS,
    ),
    # ---- the position of a definition ----
    Mutant(
        name="origin: the position is that of the DSL instead of its caller",
        file=ORIGIN,
        old=(
            "                if not _in_package(frame):\n"
            "                    return Origin(frame.f_code.co_filename, frame.f_lineno)\n"
            "                outermost_of_package = frame\n"
        ),
        new="                return Origin(frame.f_code.co_filename, frame.f_lineno)\n",
        tests=DEFINITION_TESTS,
    ),
    Mutant(
        name="origin: a position is rendered with its whole path",
        file=ORIGIN,
        old="        return f\"{'/'.join(elements[-_RENDERED_PATH_ELEMENTS:])}:{self.line}\"\n",
        new="        return f\"{'/'.join(elements)}:{self.line}\"\n",
        tests=DEFINITION_TESTS,
    ),
)


PLANNING_MUTANTS: Final = (
    # ---- the translation of a module to a problem (spec-api §9.1) ----
    Mutant(
        name="translation: with Roots.everything() every key of the module is a required root",
        file=PLANNER,
        old="            optional.update((key, True) for key in bound if key not in optional)\n",
        new="            optional.update((key, False) for key in bound if key not in optional)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: the keys of Roots.target are optional roots",
        file=PLANNER,
        old="        optional: dict[DIKey[object], bool] = dict.fromkeys(roots.keys, False)\n",
        new="        optional: dict[DIKey[object], bool] = dict.fromkeys(roots.keys, True)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: Roots.everything() names no root",
        file=PLANNER,
        old=("        if roots.is_everything:\n            bound = module.keys()\n"),
        new=("        if False:\n            bound = module.keys()\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: an optional parameter is a required dependency",
        file=PLANNER,
        old="            solver.Dep(wire.key, wire.param.optional) for wire in wires if isinstance(wire, _Needed)\n",
        new="            solver.Dep(wire.key, False) for wire in wires if isinstance(wire, _Needed)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a key is available only where its own scope binds it",
        file=PLANNER,
        old="            at = here.parent\n",
        new="            at = NONE\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a local dependency is not available",
        file=PLANNER,
        old="            if key in here.bound or key in here.local or key == here.own:\n",
        new="            if key in here.bound or key == here.own:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: what the surroundings provide is not available",
        file=PLANNER,
        old="        return self._outside(key)\n",
        new="        return False\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a modification makes its key available",
        file=PLANNER,
        old="        binding.key for binding in module.bindings if binding.kind is not BindingKind.MODIFY\n",
        new="        binding.key for binding in module.bindings\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: an automatic logger is a dependency although nothing can provide it",
        file=PLANNER,
        old=(
            "        if param.auto_logger and not self._available(scope, param.key):\n"
            "            return _Fixed(param, Source.LOGGER)\n"
        ),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: the automatic logger replaces a logger that is available",
        file=PLANNER,
        old=(
            "        if param.auto_logger and not self._available(scope, param.key):\n"
            "            return _Fixed(param, Source.LOGGER)\n"
        ),
        new=("        if param.auto_logger:\n            return _Fixed(param, Source.LOGGER)\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a parameter of a factory whose key is not available is a dependency",
        file=PLANNER,
        old="            return _Fixed(param, Source.ASSISTED)\n",
        new="            return wire\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a parameter of a factory whose key is available is assisted",
        file=PLANNER,
        old=(
            "            and param.passing is not Passing.NOT_PASSED\n"
            "            and not self._available(scope, param.key)\n"
        ),
        new="            and param.passing is not Passing.NOT_PASSED\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: an added dependency of a factory is assisted",
        file=PLANNER,
        old=(
            "            isinstance(wire, _Needed)\n"
            "            and param.passing is not Passing.NOT_PASSED\n"
        ),
        new="            isinstance(wire, _Needed)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: the first parameter of a modification is a dependency",
        file=PLANNER,
        old="        return (_Fixed(params[0], Source.SELF), *others)\n",
        new="        return (self._wire(scope, params[0]), *others)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a further parameter of the modified key is a dependency",
        file=PLANNER,
        old="            _Fixed(param, Source.SELF) if param.key == modified else self._wire(scope, param)\n",
        new="            self._wire(scope, param)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a reference does not depend on its target",
        file=PLANNER,
        old="                    references = (solver.Dep(self._key(scope, referred), optional=False),)\n",
        new="                    references = ()\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a reference is an optional dependency on its target",
        file=PLANNER,
        old="                    references = (solver.Dep(self._key(scope, referred), optional=False),)\n",
        new="                    references = (solver.Dep(self._key(scope, referred), optional=True),)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a weak reference is a required dependency",
        file=PLANNER,
        old="                if weak:\n",
        new="                if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a subcontext does not depend on what its runs produce",
        file=PLANNER,
        old="                references = (solver.Dep(self._key(opens, result), optional=False),)\n",
        new="                references = ()\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a key that a subcontext does not bind is not taken from around it",
        file=PLANNER,
        old=(
            "                provided.append(False)\n"
            "                fallback.append(self._key(inside.parent, scoped.key))\n"
        ),
        new=("                provided.append(False)\n                fallback.append(NONE)\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a local dependency is taken from around the subcontext",
        file=PLANNER,
        old="            elif scoped.key in inside.local or scoped.key == inside.own:\n",
        new="            elif scoped.key == inside.own:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: the subcontext is not provided inside itself",
        file=PLANNER,
        old="            elif scoped.key in inside.local or scoped.key == inside.own:\n",
        new="            elif scoped.key in inside.local:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: what the surroundings provide is missing",
        file=PLANNER,
        old="                provided.append(self._outside(scoped.key))\n",
        new="                provided.append(False)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: the conditions of the bindings are dropped",
        file=PLANNER,
        old="                key, kind, self._space.points(binding.tags), (*references, *needed), target\n",
        new="                key, kind, (), (*references, *needed), target\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: a declared set without elements is not a set",
        file=PLANNER,
        old=(
            "            case BindingKind.SET:\n"
            "                self._sets.add(key)\n"
            "                return\n"
        ),
        new=("            case BindingKind.SET:\n                return\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: the parameters of a resource are not dependencies",
        file=PLANNER,
        old="                wires = tuple(self._wire(scope, param) for param in lifecycle.acquire.params)\n",
        new="                wires = ()\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: the parameters of a consumer are not roots",
        file=PLANNER,
        old="        if consumer is not None:\n",
        new="        if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: an optional parameter of a consumer is a required root",
        file=PLANNER,
        old="                optional[param.key] = optional.get(param.key, True) and param.optional\n",
        new="                optional[param.key] = False\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: an optional parameter of a consumer makes a required root optional",
        file=PLANNER,
        old="                optional[param.key] = optional.get(param.key, True) and param.optional\n",
        new="                optional[param.key] = param.optional\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="translation: the logger of a consumer is a root although nothing can provide it",
        file=PLANNER,
        old=(
            "                if param.auto_logger and not self._available(_TOP, param.key):\n"
            "                    continue\n"
        ),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="planner: two axes with one name are accepted",
        file=PLANNER,
        old=(
            "            first = by_name.setdefault(axis.axis_name(), axis)\n"
            "            if first is not axis:\n"
        ),
        new=(
            "            first = by_name.setdefault(axis.axis_name(), axis)\n"
            "            if False:\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="planner: the activation is ignored",
        file=PLANNER,
        old="    solution = translation.compiled.solve(space.activation(input.activation))\n",
        new="    solution = translation.compiled.solve(space.activation(Activation.empty()))\n",
        tests=HIGH_TESTS,
    ),
    # ---- the order of the steps and what a step holds (spec-api §9.2) ----
    Mutant(
        name="order: among the steps that could come next the one defined last comes first",
        file=PLANNER,
        old="            return self.first[key] if definition == NONE else self.slots[definition].position\n",
        new="            return -(self.first[key] if definition == NONE else self.slots[definition].position)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="order: what comes from outside is ordered after the bindings",
        file=PLANNER,
        old=(
            "            if solution.status[key] is not Status.BOUND:\n"
            "                return NONE\n"
        ),
        new=(
            "            if solution.status[key] is not Status.BOUND:\n"
            "                return len(self.slots)\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="order: a step is ready as soon as one of its dependencies is done",
        file=PLANNER,
        old="                if waiting[dependent] == 0:\n",
        new="                if waiting[dependent] >= 0:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: a retained weak reference is no dependency of its step",
        file=PLANNER,
        old=("            if bound.target != NONE:\n                add(bound.target)\n"),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: a subcontext does not depend on what its runs take from the plan",
        file=PLANNER,
        old=(
            "                for inner in self.scope_keys[opened]:\n"
            "                    if status[inner] is Status.DELEGATED:\n"
            "                        add(problem.fallback[inner])\n"
            "                continue\n"
        ),
        new="                continue\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: a local dependency is an import",
        file=PLANNER,
        old=(
            "            if status[key] is Status.IMPORTED and named in self.scopes[scope].local:\n"
            "                kind = StepKind.LOCAL\n"
            "            elif status[key] is not Status.BOUND:\n"
        ),
        new="            if status[key] is not Status.BOUND:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: the modifications are not in the step",
        file=PLANNER,
        old="                modifications = tuple(self._call(by, solution) for by in solution.mutators[key])\n",
        new="                modifications = ()\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: the modifications are listed last first",
        file=PLANNER,
        old="                modifications = tuple(self._call(by, solution) for by in solution.mutators[key])\n",
        new=(
            "                modifications = tuple(\n"
            "                    self._call(by, solution) for by in reversed(solution.mutators[key])\n"
            "                )\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: the elements of a set are listed last first",
        file=PLANNER,
        old="                elements = tuple(self._call(member, solution) for member in solution.members[key])\n",
        new=(
            "                elements = tuple(\n"
            "                    self._call(member, solution) for member in reversed(solution.members[key])\n"
            "                )\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: the step of a subcontext has no plan of a run",
        file=PLANNER,
        old=("                if opened != NONE:\n                    subplan = runs[opened]\n"),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: an optional root without a component is listed as a root",
        file=PLANNER,
        old="                self.keys[root.key].key for root in problem.roots if status[root.key] in _PRESENT\n",
        new="                self.keys[root.key].key for root in problem.roots\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: an absent optional parameter has the source of a component",
        file=PLANNER,
        old="                    if solution.status[key] in _PRESENT:\n",
        new="                    if True:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: a plan does not carry the activation it was made under",
        file=PLANNER,
        old="    return translation.plan(input.activation, solution)\n",
        new="    return translation.plan(Activation.empty(), solution)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: imports lists the local dependencies too",
        file=PLAN,
        old="        return tuple(step.key for step in self.steps if step.kind is StepKind.IMPORT)\n",
        new=(
            "        return tuple(\n"
            "            step.key for step in self.steps if step.kind in (StepKind.IMPORT, StepKind.LOCAL)\n"
            "        )\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: an asynchronous modification or element does not make the plan asynchronous",
        file=PLAN,
        old="        return (*made, *self.modifications, *self.elements)\n",
        new="        return made\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: the calls of a step leave out its modifications",
        file=PLAN,
        old="        return (*made, *self.modifications, *self.elements)\n",
        new="        return (*made, *self.elements)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: a resource whose release alone is asynchronous needs no event loop",
        file=PLAN,
        old="                return lifecycle.is_async\n",
        new="                return lifecycle.acquire.is_async\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="plan: step() finds no step",
        file=PLAN,
        old="        return None if at is None else self.steps[at]\n",
        new="        return None\n",
        tests=HIGH_TESTS,
    ),
    # ---- the text of a plan and its graph ----
    Mutant(
        name="text: the elements of a set are not rendered",
        file=PLAN,
        old='                    lines.extend(f"{inner}+ {_body(element)}" for element in step.elements)\n',
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: the modifications are not rendered",
        file=PLAN,
        old='                    lines.extend(f"{inner}modify by {_body(by)}" for by in step.modifications)\n',
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: the plan of a subcontext is not rendered",
        file=PLAN,
        old="                    if step.subplan is not None:\n",
        new="                    if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: the plan of a subcontext is not indented further",
        file=PLAN,
        old="                        lines.extend(step.subplan._lines(inner + _INDENT))\n",
        new="                        lines.extend(step.subplan._lines(inner))\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: the condition of a binding is left out of a step",
        file=PLAN,
        old=(
            '    if binding.tags:\n        parts.append("{" + choices_string(binding.tags) + "}")\n'
        ),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: the position of a binding is left out of a step",
        file=PLAN,
        old='    parts.append(f"({binding.origin})")\n',
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: a plan without roots is rendered without saying so",
        file=PLAN,
        old='    return ", ".join(str(key) for key in keys) or "(nothing)"\n',
        new='    return ", ".join(str(key) for key in keys)\n',
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: the head of a plan leaves out the activation",
        file=PLAN,
        old='        head = f"plan for {_keys_string(self.roots)} under the activation {self.activation}"\n',
        new='        head = f"plan for {_keys_string(self.roots)}"\n',
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="dot: roots are not bold",
        file=PLAN,
        old=(
            "            if step.key in roots:\n"
            '                attributes = ", style=bold"\n'
            "            elif step.kind is StepKind.IMPORT:\n"
        ),
        new="            if step.kind is StepKind.IMPORT:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="dot: imports are not dashed",
        file=PLAN,
        old='                attributes = ", style=dashed"\n',
        new='                attributes = ""\n',
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="dot: an edge goes from a dependency to the step that needs it",
        file=PLAN,
        old='            lines.extend(f"  n{at} -> n{self._index[needed]};" for needed in step.dependencies)\n',
        new='            lines.extend(f"  n{self._index[needed]} -> n{at};" for needed in step.dependencies)\n',
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="dot: the condition of a binding is left out of its node",
        file=PLAN,
        old=(
            "                    if binding.tags:\n"
            '                        label.append("{" + choices_string(binding.tags) + "}")\n'
        ),
        new="",
        tests=HIGH_TESTS,
    ),
    # ---- the issues of planning (spec-api §9.3) ----
    Mutant(
        name="issue: the path to the key at fault is dropped",
        file=PLANNER,
        old="            path=self._path(solution.path(found.key)),\n",
        new="            path=(),\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="issue: the bindings that need a missing key are not listed",
        file=PLANNER,
        old=(
            "                if parent != NONE:\n"
            "                    bindings.extend(self._asking(solution, parent, child, required=True))\n"
        ),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="issue: who needs a missing key is not looked for past a subcontext",
        file=PLANNER,
        old=(
            "                while parent != NONE and solution.status[parent] is Status.DELEGATED:\n"
            "                    child, parent = parent, solution.parent[parent]\n"
        ),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="issue: the bindings of a cycle are not listed",
        file=PLANNER,
        old="                    bindings.extend(self._asking(solution, key, following, required=False))\n",
        new="                    del following\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="issue: a binding that takes a missing key optionally is listed as needing it",
        file=PLANNER,
        old="                dep.key == needed and not (required and dep.optional)\n",
        new="                dep.key == needed\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="issue: a weak reference on a cycle is not listed",
        file=PLANNER,
        old=(
            "            if (not required and bindings[binding].target == needed)\n"
            "            or any(\n"
        ),
        new="            if any(\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="issue: a path names a key twice where it falls back",
        file=PLANNER,
        old=("            if not path or path[-1] != named:\n                path.append(named)\n"),
        new="            path.append(named)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="issue: a cycle that a fallback closes names its first key twice",
        file=PLANNER,
        old="        if len(circle) > 1 and circle[-1] == circle[0]:\n",
        new="        if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="issue: the candidates of a conflict are not listed",
        file=PLANNER,
        old="        bindings = [self.slots[binding].binding for binding in found.bindings]\n",
        new="        bindings: list[Binding] = []\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="issue: a conflict is reported as a missing binding",
        file=PLANNER,
        old="                kind = IssueKind.CONFLICTING_BINDINGS\n",
        new="                kind = IssueKind.MISSING_BINDING\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: an issue is rendered without its path",
        file=ERRORS,
        old=(
            "        if len(self.path) > 1:\n"
            '            lines.append(f"    path: {_keys_string(self.path)}")\n'
        ),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: the path of a root is rendered",
        file=ERRORS,
        old="        if len(self.path) > 1:\n",
        new="        if len(self.path) > 0:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: a cycle is rendered without the return to its first key",
        file=ERRORS,
        old='                lines.append(f"    cycle: {_keys_string((*self.cycle, self.cycle[0]))}")\n',
        new='                lines.append(f"    cycle: {_keys_string(self.cycle)}")\n',
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: the bindings of an issue are not rendered",
        file=ERRORS,
        old="        if self.bindings:\n",
        new="        if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="text: the axis without a choice is not named",
        file=ERRORS,
        old='                lines.append(f"    axis without a choice: {self.axis.axis_name()}")\n',
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="error: a planning error keeps its first issue only",
        file=ERRORS,
        old="        self.issues = tuple(issues)\n",
        new="        self.issues = tuple(issues[:1])\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="error: a planning error does not name its activation",
        file=ERRORS,
        old='        head = f"planning failed under the activation {activation}: {len(self.issues)} {noun}"\n',
        new='        head = f"planning failed: {len(self.issues)} {noun}"\n',
        tests=HIGH_TESTS,
    ),
)

REPORT_MUTANTS: Final = (
    # ---- verification through the public API (spec-api §9.4) ----
    Mutant(
        name="report: the activation of the input does not restrict the activations",
        file=VERIFY_API,
        old="        if other is not chosen\n",
        new="        if False\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: the exclusions are not passed on",
        file=VERIFY_API,
        old="        excluded=(*restricted, *(space.points(conjunction) for conjunction in excluded)),\n",
        new="        excluded=tuple(restricted),\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: the provided keys are ignored",
        file=VERIFY_API,
        old="        return key in provided or outside(key)\n",
        new="        return outside(key)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: the parent locator is ignored",
        file=VERIFY_API,
        old="        return key in provided or outside(key)\n",
        new="        return key in provided\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: an unused binding does not fail the report",
        file=VERIFY_API,
        old="            not self.incomplete and not self.failures and (self.unused_allowed or not self.unused)\n",
        new="            not self.incomplete and not self.failures\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: allow_unused has no effect",
        file=VERIFY_API,
        old="            not self.incomplete and not self.failures and (self.unused_allowed or not self.unused)\n",
        new="            not self.incomplete and not self.failures and not self.unused\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: an incomplete report is ok",
        file=VERIFY_API,
        old="            not self.incomplete and not self.failures and (self.unused_allowed or not self.unused)\n",
        new="            not self.failures and (self.unused_allowed or not self.unused)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: a binding that a failure names is listed as unused too",
        file=VERIFY_API,
        old="        if binding not in named and binding not in used\n",
        new="        if binding not in used\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: a binding that another subcontext selects is listed as unused",
        file=VERIFY_API,
        old="        if binding not in named and binding not in used\n",
        new="        if binding not in named\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: a binding that two subcontexts leave unused is listed twice",
        file=VERIFY_API,
        old="    unused = dict.fromkeys(\n",
        new="    unused = list(\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: the issue of a failure is planned under the partial activation",
        file=VERIFY_API,
        old="    solution = translation.compiled.solve(finding.example)\n",
        new="    solution = translation.compiled.solve(finding.cube)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: under is the counterexample",
        file=VERIFY_API,
        old="            under=space.activation_of(finding.cube),\n",
        new="            under=space.activation_of(finding.example),\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: the counterexample is the partial activation",
        file=VERIFY_API,
        old="            counterexample=space.activation_of(finding.example),\n",
        new="            counterexample=space.activation_of(finding.cube),\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: the regions of a failure are not counted",
        file=VERIFY_API,
        old="            regions=finding.regions,\n",
        new="            regions=1,\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: verification without roots passes",
        file=VERIFY_API,
        old="    if not input.roots.is_everything and not input.roots.keys:\n",
        new="    if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: an exclusion without choices is accepted",
        file=VERIFY_API,
        old="        if len(conjunction) == 0:\n",
        new="        if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: a faulty exclusion is accepted",
        file=VERIFY_API,
        old='        problems.extend(f"exclusion {at}: {problem}" for problem in choices_problems(conjunction))\n',
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: a choice given twice in an exclusion is two points",
        file=VERIFY_API,
        old="    excluded = [tuple(dict.fromkeys(conjunction)) for conjunction in exclude]\n",
        new="    excluded = [tuple(conjunction) for conjunction in exclude]\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: a cycle that planning closes at another key is not the cycle of the finding",
        file=VERIFY_API,
        old=("    at = circle.index(other[0])\n    return circle[at:] + circle[:at] == other\n"),
        new="    return circle == other\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: a cycle is described as verification found it, not as planning reports it",
        file=VERIFY_API,
        old="            if issue.kind is found.kind and _same_circle(issue.cycle, found.cycle):\n",
        new="            if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: raise_if_failed never raises",
        file=VERIFY_API,
        old=("        if not self.ok:\n            raise VerificationError(self)\n"),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: an incomplete report is rendered as a verdict",
        file=VERIFY_API,
        old=("        if self.incomplete:\n            head = (\n"),
        new=("        if False:\n            head = (\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: the unused bindings are not rendered",
        file=VERIFY_API,
        old=(
            "        if self.unused:\n"
            '            lines = ["never selected under any permitted activation:"]\n'
        ),
        new=(
            "        if False:\n"
            '            lines = ["never selected under any permitted activation:"]\n'
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: a failure does not say that it shows under more activations",
        file=VERIFY_API,
        old='        more = f" (and under {self.regions - 1} more)" if self.regions > 1 else ""\n',
        new='        more = ""\n',
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: a budget that is not positive is accepted",
        file=INJECTOR,
        old="        if budget is not None and budget <= 0:\n",
        new="        if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: the budget is not passed on",
        file=INJECTOR,
        old="            DEFAULT_BUDGET if budget is None else budget,\n",
        new="            DEFAULT_BUDGET,\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="report: allow_unused is not passed on",
        file=INJECTOR,
        old="            allow_unused,\n",
        new="            False,\n",
        tests=HIGH_TESTS,
    ),
)

PROVISION_MUTANTS: Final = (
    # ---- provisioning (spec-api §10) ----
    Mutant(
        name="produce: a plan that needs an event loop is executed without one",
        file=PROVISION,
        old="    if not may_await:\n",
        new="    if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: a closed parent locator is accepted",
        file=PROVISION,
        old="    if parent is not None and parent.closed:\n",
        new="    if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: a missing import is found only when a step needs it",
        file=PROVISION,
        old="        if step.kind is StepKind.IMPORT and (parent is None or not parent.has(step.key)):\n",
        new="        if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: a local dependency without a value is accepted",
        file=PROVISION,
        old="        if step.kind is StepKind.LOCAL and step.key not in local:\n",
        new="        if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: what a provider acquired is not recorded",
        file=PROVISION,
        old="                    self.components.held.append(held)\n",
        new="                    del held\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: the failures of releasing are not in the error of the provider",
        file=PROVISION,
        old="        cleanup = await _abandon(self.locator)\n",
        new="        cleanup = None\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: an interrupt leaves what was acquired unreleased",
        file=PROVISION,
        old="        cleanup = await _abandon(locator)\n",
        new="        cleanup = None\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: a failure of releasing is not noted on an interrupt",
        file=PROVISION,
        old='            annotate(stop, f"releasing what had been acquired also failed: {cleanup}")\n',
        new="            pass\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: the failure of a provider is raised as it is",
        file=PROVISION,
        old=(
            "        except Exception as error:\n"
            "            raise await self._failed(step, call, error_text(error)) from error\n"
        ),
        new=("        except Exception:\n            raise\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: the error of a provider is not raised from its cause",
        file=PROVISION,
        old="            raise await self._failed(step, call, error_text(error)) from error\n",
        new="            raise await self._failed(step, call, error_text(error)) from None\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: the result of a modification is dropped",
        file=PROVISION,
        old="                    value = await self._provide(step, modification, value)\n",
        new="                    await self._provide(step, modification, value)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: a member that cannot be in a set fails as it is",
        file=PROVISION,
        old=(
            "                    except Exception as error:\n"
            '                        reason = f"its result cannot be a member of a set: {error_text(error)}"\n'
            "                        raise await self._failed(step, element, reason) from error\n"
        ),
        new=("                    except Exception:\n                        raise\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: nothing is injected into a factory",
        file=PROVISION,
        old="                injected = self._arguments(call, functoid, so_far)\n",
        new="                injected: dict[str, object] = {}\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: an automatic logger is the root logger",
        file=PROVISION,
        old="                    arguments[param.name] = logging.getLogger(functoid.name)\n",
        new="                    arguments[param.name] = logging.getLogger()\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: an absent optional parameter receives None instead of its default",
        file=PROVISION,
        old=("                case Source.ABSENT:\n                    pass\n"),
        new=(
            "                case Source.ABSENT:\n"
            "                    arguments[param.name] = None\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: a component of the parent wins over the one that the plan made",
        file=PROVISION,
        old=("        if key in instances:\n            return instances[key]\n"),
        new=(
            "        if key in instances and (self.parent is None or not self.parent.has(key)):\n"
            "            return instances[key]\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: the keys that were constructed are not recorded",
        file=PROVISION,
        old="        self.components.made.append(step.key)\n",
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: the event loop gets no turn after the last step",
        file=PROVISION,
        old="            await asyncio.sleep(0)\n",
        new="            pass\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: the runs of a subcontext are children of the parent of its locator",
        file=PROVISION,
        old="                    step.key, local_keys, result, step.subplan, self.locator, execute, {}\n",
        new="                    step.key, local_keys, result, step.subplan, self.parent or self.locator, execute, {}\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: the parent locator is not passed to the execution",
        file=INJECTOR,
        old="        return complete(execute(plan, self._parent, {}, False))\n",
        new="        return complete(execute(plan, None, {}, False))\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: produce_async refuses what is asynchronous",
        file=INJECTOR,
        old="        return await execute(plan, self._parent, {}, True)\n",
        new="        return await execute(plan, self._parent, {}, False)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="produce: the parent locator is ignored by planning",
        file=INJECTOR,
        old="        return _planner.nothing_outside if self._parent is None else self._parent.has\n",
        new="        return _planner.nothing_outside\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="run: the components are not released after the function",
        file=INJECTOR,
        old=(
            "        with self.produce(plan) as locator:\n"
            "            # through the functoid that was planned: the function is read once\n"
            "            return call_in(locator, consumer)\n"
        ),
        new=("        locator = self.produce(plan)\n        return call_in(locator, consumer)\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="run: produce_run accepts a function declared with async def",
        file=INJECTOR,
        old=("        if consumer.is_async:\n            raise DistageError(\n"),
        new=("        if False:\n            raise DistageError(\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="run: the parameters of the function are not roots",
        file=INJECTOR,
        old=(
            "        plan = _planner.plan_for(input, consumer, self._outside())\n"
            "        with self.produce(plan) as locator:\n"
        ),
        new=(
            "        plan = _planner.plan(input, self._outside())\n"
            "        with self.produce(plan) as locator:\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="run: produce_run_async does not await the function",
        file=INJECTOR,
        old=(
            "            if consumer.is_async:\n"
            "                return await typing.cast(Awaitable[object], result)\n"
        ),
        new="",
        tests=HIGH_TESTS,
    ),
    # ---- locators and the release of resources ----
    Mutant(
        name="locator: releases run in the order of acquisition",
        file=LOCATOR,
        old="    for item in reversed(held):\n",
        new="    for item in held:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: a release that fails stops the others",
        file=LOCATOR,
        old=(
            "            failures.append(error)\n"
            '            texts.append(f"release of {item.key}: {error_text(error)}")\n'
        ),
        new='            raise ReleaseError(f"release of {item.key}: {error_text(error)}", [error]) from None\n',
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: the failures of releases are swallowed",
        file=LOCATOR,
        old=("    if cleanup is not None:\n        raise cleanup\n"),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: an interrupt of a release stops the others",
        file=LOCATOR,
        old=(
            "        except BaseException as stop:\n"
            "            if interruption is None:\n"
            "                interruption = stop\n"
            "            else:\n"
            "                annotate(\n"
            "                    interruption,\n"
            '                    f"the release of {item.key} was interrupted as well: {error_text(stop)}",\n'
            "                )\n"
        ),
        new=("        except BaseException:\n            raise\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: an interrupt of a release is swallowed",
        file=LOCATOR,
        old="        raise interruption\n",
        new="        pass\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: the failures of other releases are not noted on an interrupt",
        file=LOCATOR,
        old='            annotate(interruption, f"releases failed as well: {cleanup}")\n',
        new="            pass\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: a failed release has no note that names its key",
        file=LOCATOR,
        old='            annotate(error, f"raised by the release of {item.key}")\n',
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: components can be read after close",
        file=LOCATOR,
        old=(
            "        if self._closed:\n"
            '            raise LocatorClosedError("the locator is closed")\n'
        ),
        new="        pass\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: a closed locator still has its components",
        file=LOCATOR,
        old="        return not self._closed and self._find(wanted) is not _Absent.ABSENT\n",
        new="        return self._find(wanted) is not _Absent.ABSENT\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: a child does not see the components of its parent",
        file=LOCATOR,
        old="            at = at._parent\n",
        new="            at = None\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: a component that is None is missing",
        file=LOCATOR,
        old="            if value is not _Absent.ABSENT:\n",
        new="            if value is not _Absent.ABSENT and value is not None:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: get returns a marker for a missing component",
        file=LOCATOR,
        old=(
            "        if value is _Absent.ABSENT:\n            raise MissingInstanceError(wanted)\n"
        ),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: find raises for a missing component",
        file=LOCATOR,
        old="        return None if value is _Absent.ABSENT else typing.cast(T, value)\n",
        new=(
            "        if value is _Absent.ABSENT:\n"
            "            raise MissingInstanceError(wanted)\n"
            "        return typing.cast(T, value)\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: a key given together with a name is accepted",
        file=LOCATOR,
        old=("        if name is not None:\n            raise DefinitionError(\n"),
        new=("        if False:\n            raise DefinitionError(\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: close releases what must be awaited",
        file=LOCATOR,
        old="            if not asynchronous:\n",
        new="            if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: a locator that refuses to close synchronously counts as closed",
        file=LOCATOR,
        old=("            held = self._components.held\n            if not asynchronous:\n"),
        new=(
            "            held = self._components.held\n"
            "            self._closed = True\n"
            "            if not asynchronous:\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: closing does not mark the locator as closed",
        file=LOCATOR,
        old=("            self._closed = True\n            taken = list(held)\n"),
        new="            taken = list(held)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: closing again releases again",
        file=LOCATOR,
        old="            held.clear()\n",
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: close does not hold the lock while it releases",
        file=LOCATOR,
        old=(
            "        with self._closing:\n"
            "            complete(_release(self._take(asynchronous=False)))\n"
        ),
        new="        complete(_release(self._take(asynchronous=False)))\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: a locator that was never closed warns of nothing",
        file=LOCATOR,
        old=('        if held:\n            keys = ", ".join(str(item.key) for item in held)\n'),
        new=('        if False:\n            keys = ", ".join(str(item.key) for item in held)\n'),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: leaving a with block does not close",
        file=LOCATOR,
        old=("            self.close()\n        except ReleaseError as cleanup:\n"),
        new=("            pass\n        except ReleaseError as cleanup:\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: leaving an async with block does not close",
        file=LOCATOR,
        old=("            await self.aclose()\n        except ReleaseError as cleanup:\n"),
        new=("            pass\n        except ReleaseError as cleanup:\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: a failure of closing replaces an interrupt",
        file=LOCATOR,
        old="    if failure is None or isinstance(failure, Exception):\n",
        new="    if True:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: a failure of closing after an exception is only a note",
        file=LOCATOR,
        old="    if failure is None or isinstance(failure, Exception):\n",
        new="    if failure is None:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="locator: a failure of closing is not raised from the exception of the block",
        file=LOCATOR,
        old="        raise cleanup from failure\n",
        new="        raise cleanup from None\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="run: the automatic logger wins over a component",
        file=LOCATOR,
        old=(
            "        if locator.has(param.key):\n"
            "            arguments[param.name] = locator.get(param.key)\n"
            "        elif param.auto_logger:\n"
            "            arguments[param.name] = logging.getLogger(functoid.name)\n"
        ),
        new=(
            "        if param.auto_logger:\n"
            "            arguments[param.name] = logging.getLogger(functoid.name)\n"
            "        elif locator.has(param.key):\n"
            "            arguments[param.name] = locator.get(param.key)\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="run: a required parameter without a component is left out",
        file=LOCATOR,
        old="        elif not param.optional:\n",
        new="        elif False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="run: the logger of a function is the root logger",
        file=LOCATOR,
        old="            arguments[param.name] = logging.getLogger(functoid.name)\n",
        new="            arguments[param.name] = logging.getLogger()\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="run: a missing component does not say which parameter needs it",
        file=LOCATOR,
        old='            error.add_note(f"needed by the parameter {param.name!r} of {functoid.name}")\n',
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="run: run accepts a function declared with async def",
        file=LOCATOR,
        old=("        if functoid.is_async:\n            raise DistageError(\n"),
        new=("        if False:\n            raise DistageError(\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="diagnostics: an exception whose text cannot be built stops the report",
        file=LOCATOR,
        old=("    try:\n        text = str(error)\n    except Exception:\n        return name\n"),
        new="    text = str(error)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="diagnostics: an exception that takes no notes stops the cleanup",
        file=LOCATOR,
        old=("    try:\n        error.add_note(note)\n    except Exception:\n        return\n"),
        new="    error.add_note(note)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="diagnostics: an exception without a text is rendered with a colon",
        file=LOCATOR,
        old='    return f"{name}: {text}" if text else name\n',
        new='    return f"{name}: {text}"\n',
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="error: a provisioning error does not name its provider",
        file=ERRORS,
        old="        elif provider is None:\n",
        new="        elif True:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="error: the failures of the cleanup are left out of a provisioning error",
        file=ERRORS,
        old=("        if cleanup is not None:\n            message += "),
        new=("        if False:\n            message += "),
        tests=HIGH_TESTS,
    ),
    # ---- factories ----
    Mutant(
        name="factory: too many positional arguments are accepted",
        file=FACTORY,
        old="        if len(args) > len(assisted):\n",
        new="        if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="factory: an argument given by position and by name is accepted",
        file=FACTORY,
        old=(
            "            if name in given:\n"
            '                problems.append(f"{name!r} is given by position and by name")\n'
            "            elif name in names:\n"
        ),
        new="            if name in names:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="factory: an injected parameter can be given by name",
        file=FACTORY,
        old='                problems.append(f"{name!r} is injected and cannot be given")\n',
        new="                given[name] = value\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="factory: an argument that names no parameter is ignored",
        file=FACTORY,
        old='                problems.append(f"no parameter {name!r}")\n',
        new="                pass\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="factory: a missing assisted argument is accepted",
        file=FACTORY,
        old="            if param.name not in given and not param.optional\n",
        new="            if False\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="factory: an optional assisted parameter must be given",
        file=FACTORY,
        old="            if param.name not in given and not param.optional\n",
        new="            if param.name not in given\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="factory: a call loses what was injected",
        file=FACTORY,
        old="        return {**self._injected, **given}\n",
        new="        return dict(given)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="factory: positional arguments fill the assisted parameters last first",
        file=FACTORY,
        old="            param.name: value for param, value in zip(assisted, args, strict=False)\n",
        new="            param.name: value for param, value in zip(reversed(assisted), args, strict=False)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="factory: an assisted parameter cannot be given by name",
        file=FACTORY,
        old=("            elif name in names:\n                given[name] = value\n"),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="factory: create runs a constructor declared with async def",
        file=FACTORY,
        old=("        if self._functoid.is_async:\n            raise DistageError(\n"),
        new=("        if False:\n            raise DistageError(\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="factory: create_async does not await the constructor",
        file=FACTORY,
        old=(
            "        if self._functoid.is_async:\n"
            "            return await typing.cast(Awaitable[X], made)\n"
        ),
        new="",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="factory: the error does not list the assisted parameters",
        file=FACTORY,
        old='                f"(assisted parameters: {listed})"\n',
        new='                ""\n',
        tests=HIGH_TESTS,
    ),
    # ---- subcontexts ----
    Mutant(
        name="subcontext: a local dependency that is not declared is accepted",
        file=SUBCONTEXT,
        old="        if wanted not in self._declared:\n",
        new="        if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="subcontext: a local dependency given twice is accepted",
        file=SUBCONTEXT,
        old="        if wanted in self._provided:\n",
        new="        if False:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="subcontext: provide changes the subcontext it is called on",
        file=SUBCONTEXT,
        old=("        return Subcontext(\n            self._key,\n            self._declared,\n"),
        new=(
            "        self._provided[wanted] = value\n"
            "        return Subcontext(\n"
            "            self._key,\n"
            "            self._declared,\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="subcontext: a local dependency that is not given is found by a constructor",
        file=SUBCONTEXT,
        old=("        if missing:\n            noun = "),
        new=("        if False:\n            noun = "),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="subcontext: a value that the run does not need is passed to it",
        file=SUBCONTEXT,
        old="        local = {key: self._provided[key] for key in needed}\n",
        new="        local = dict(self._provided)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="subcontext: runs are children of the parent of the locator that holds the subcontext",
        file=SUBCONTEXT,
        old="        return self._execute(self._plan, self._parent, local, may_await)\n",
        new="        return self._execute(self._plan, self._parent.parent, local, may_await)\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="subcontext: the components of a run are not released",
        file=SUBCONTEXT,
        old=(
            "        with complete(self._run(may_await=False)) as child:\n"
            "            yield child.get(self._result)\n"
        ),
        new=(
            "        child = complete(self._run(may_await=False))\n"
            "        yield child.get(self._result)\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="subcontext: the components of an asynchronous run are not released",
        file=SUBCONTEXT,
        old=(
            "        async with await self._run(may_await=True) as child:\n"
            "            yield child.get(self._result)\n"
        ),
        new=(
            "        child = await self._run(may_await=True)\n"
            "        yield child.get(self._result)\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="subcontext: a run gives the subcontext instead of what it makes",
        file=SUBCONTEXT,
        old=(
            "        with complete(self._run(may_await=False)) as child:\n"
            "            yield child.get(self._result)\n"
        ),
        new=(
            "        with complete(self._run(may_await=False)) as child:\n"
            "            yield child.get(self._key)\n"
        ),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="subcontext: produce_run accepts a function declared with async def",
        file=SUBCONTEXT,
        old=(
            "        if callable_kind(fn) is CallableKind.COROUTINE:\n"
            "            raise DistageError(\n"
        ),
        new=("        if False:\n            raise DistageError(\n"),
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="subcontext: the asynchronous run refuses what is asynchronous",
        file=SUBCONTEXT,
        old="        async with await self._run(may_await=True) as child:\n",
        new="        async with await self._run(may_await=False) as child:\n",
        tests=HIGH_TESTS,
    ),
    Mutant(
        name="subcontext: produce_run_async does not await the function",
        file=SUBCONTEXT,
        old=(
            "            if callable_kind(fn) is CallableKind.COROUTINE:\n"
            "                return await typing.cast(Awaitable[object], result)\n"
        ),
        new="",
        tests=HIGH_TESTS,
    ),
)

ROLES_MUTANTS: Final = (
    # ---- the roles of a module (spec-roles; Gore's docs/roles.md) ----
    Mutant(
        name="roles: two components under one role name are accepted",
        file=R_INFO,
        old="        if role.key != binding.key:\n",
        new="        if False:\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: a binding that is marked as a role twice is accepted",
        file=R_INFO,
        old=("        if len(tags) > 1:\n            problems.append(\n"),
        new=("        if False:\n            problems.append(\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: a role bound under two conditions has one binding",
        file=R_INFO,
        old="        variants.append(RoleVariant(role, len(variants), binding))\n",
        new=(
            "        if all(variant.role is not role for variant in variants):\n"
            "            variants.append(RoleVariant(role, len(variants), binding))\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: the available roles are listed in the order of the module",
        file=R_INFO,
        old="    return tuple(sorted(by_id.values(), key=lambda role: role.descriptor.id)), tuple(variants)\n",
        new="    return tuple(by_id.values()), tuple(variants)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: every available role is marked as launched",
        file=R_INFO,
        old="            f\"{'[+]' if role.descriptor.id in required else '[ ]'} {role}\"\n",
        new='            f"[+] {role}"\n',
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: an application without roles lists nothing",
        file=R_INFO,
        old=('    if lines == "":\n        return "the application declares no roles"\n'),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: the bundled roles count as roles of the application",
        file=R_LAUNCHER,
        old=("        if role.bundled:\n            continue\n"),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: a task is an element of the set of services",
        file=R_LAUNCHER,
        old=("            case RoleKind.TASK:\n                key = tasks\n"),
        new=("            case RoleKind.TASK:\n                key = services\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: the entry of a role exists whatever the condition of its binding",
        file=R_LAUNCHER,
        old="            Binding(key, BindingKind.ELEMENT, declared.tags, entry, declared.origin, ())\n",
        new="            Binding(key, BindingKind.ELEMENT, frozenset(), entry, declared.origin, ())\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: what the launcher provides overrides the application",
        file=R_LAUNCHER,
        old="        return _launcher_module(parts, variants).overridden_by(self.module)\n",
        new="        return self.module.overridden_by(_launcher_module(parts, variants))\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: a role name that starts with a colon is accepted",
        file=R_ROLE,
        old='        elif self.id.startswith(":") or any(character.isspace() for character in self.id):\n',
        new="        elif any(character.isspace() for character in self.id):\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: a role without a name is accepted",
        file=R_ROLE,
        old=(
            '        if self.id == "":\n'
            '            problem = "a role needs a name: the id of its descriptor is empty"\n'
            "        elif"
        ),
        new="        if",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="roles: a class that is a task and a service is a role",
        file=R_ROLE,
        old="    if is_task == is_service:\n",
        new="    if not is_task and not is_service:\n",
        tests=ROLES_TESTS,
    ),
    # ---- the checks before anything is constructed ----
    Mutant(
        name="launcher: an unknown role is left out silently",
        file=R_LAUNCHER,
        old=('        if unknown:\n            raise RoleAppError(f"unknown roles: '),
        new=('        if False:\n            raise RoleAppError(f"unknown roles: '),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: a launch without roles succeeds",
        file=R_LAUNCHER,
        old="        if not args.roles:\n",
        new="        if False:\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the arguments of a role are not checked",
        file=R_LAUNCHER,
        old=(
            "            except cli.UsageError as error:\n"
            "                raise RoleAppError(\n"
            '                    f"the arguments of the role'
        ),
        new=(
            "            except cli.UsageError:\n"
            "                continue\n"
            "                raise RoleAppError(\n"
            '                    f"the arguments of the role'
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: a role accepts free arguments whatever it declares",
        file=R_LAUNCHER,
        old="                    given.role_parameters, free_args_allowed=role.descriptor.free_args\n",
        new="                    given.role_parameters, free_args_allowed=True\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: free arguments are accepted before the first role",
        file=R_LAUNCHER,
        old="            self._all_options().check(global_parameters, free_args_allowed=False)\n",
        new="            self._all_options().check(global_parameters, free_args_allowed=True)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the options of the application are unknown to the launcher",
        file=R_LAUNCHER,
        old="            self._all_options().check(global_parameters, free_args_allowed=False)\n",
        new="            LAUNCHER_OPTIONS.check(global_parameters, free_args_allowed=False)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: an option of the application that clashes with one of the launcher is accepted",
        file=R_LAUNCHER,
        old=(
            "        try:\n"
            "            self._all_options()\n"
            "        except cli.ParserDefinitionError as error:\n"
        ),
        new=(
            "        try:\n            pass\n        except cli.ParserDefinitionError as error:\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: a role named twice is raised as the parser reports it",
        file=R_LAUNCHER,
        old=(
            "        except cli.DuplicatedRolesError as error:\n"
            '            raise RoleAppError(f"{error}\\n\\n{cli.EXAMPLE}") from error\n'
        ),
        new=("        except cli.DuplicatedRolesError:\n            raise\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the message about an unknown role does not list the roles",
        file=R_LAUNCHER,
        old="            raise RoleAppError(f\"unknown roles: {', '.join(unknown)}\\n\\n{role_list(available)}\")\n",
        new="            raise RoleAppError(f\"unknown roles: {', '.join(unknown)}\")\n",
        tests=ROLES_TESTS,
    ),
    # ---- required roles, the plan and the order ----
    Mutant(
        name="launcher: a required role runs again when the command line names it",
        file=R_LAUNCHER,
        old=(
            "    roles = {role.role: role for role in named}\n"
            "    for role in required:\n"
            "        roles.setdefault(role.role, role)\n"
            "    return tuple(roles.values())\n"
        ),
        new="    return (*named, *required)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the arguments of a required role win over those of the command line",
        file=R_LAUNCHER,
        old="        roles.setdefault(role.role, role)\n",
        new="        roles[role.role] = role\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the required roles are not launched",
        file=R_LAUNCHER,
        old="        args = cli.RoleAppArgs(global_parameters, _with_required(parsed.roles, self.required_roles))\n",
        new="        args = cli.RoleAppArgs(global_parameters, parsed.roles)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: every role gets the arguments of the first",
        file=R_LAUNCHER,
        old="            _Entrypoint(role, args.role_parameters, locator.get(role.key))\n",
        new=(
            "            _Entrypoint(\n"
            "                role, self.prepared.args.roles[0].role_parameters, locator.get(role.key)\n"
            "            )\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: a service named before a task starts before it",
        file=R_LAUNCHER,
        old=(
            "        tasks = [entry for entry in entrypoints if entry.role.kind is RoleKind.TASK]\n"
            "        services = [entry for entry in entrypoints if entry.role.kind is RoleKind.SERVICE]\n"
        ),
        new=("        tasks = entrypoints\n        services: list[_Entrypoint] = []\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: services are stopped in the order they started",
        file=R_LAUNCHER,
        old=(
            "        for service in reversed(running):\n"
            "            if service.stop is None:\n"
            "                continue\n"
            "            try:\n"
            "                await awaited(service.stop())\n"
            "            except Exception as error:\n"
            "                failures.add(\n"
        ),
        new=(
            "        for service in running:\n"
            "            if service.stop is None:\n"
            "                continue\n"
            "            try:\n"
            "                await awaited(service.stop())\n"
            "            except Exception as error:\n"
            "                failures.add(\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the default activation wins over the command line",
        file=R_LAUNCHER,
        old="            activation=self.default_activation.with_choices(*choices),\n",
        new="            activation=Activation(*choices).with_choices(*self.default_activation.choices),\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the default activation is ignored",
        file=R_LAUNCHER,
        old="            activation=self.default_activation.with_choices(*choices),\n",
        new="            activation=Activation(*choices),\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: ExitImmediately is ignored",
        file=R_LAUNCHER,
        old=("        if self.config.exit_immediately:\n            return\n"),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the launcher does not wait for a request to stop",
        file=R_LAUNCHER,
        old=("        if self.config.exit_immediately:\n            return\n"),
        new=("        if True:\n            return\n"),
        tests=ROLES_TESTS,
    ),
    # ---- the failure table ----
    Mutant(
        name="launcher: a task that fails does not end the launch",
        file=R_LAUNCHER,
        old=(
            "            except Exception as error:\n"
            '                raise RoleAppError.caused(f"the task :{entry.id} failed", error) from error\n'
        ),
        new=("            except Exception:\n                pass\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the failure of a task is raised as it is",
        file=R_LAUNCHER,
        old=(
            "            except Exception as error:\n"
            '                raise RoleAppError.caused(f"the task :{entry.id} failed", error) from error\n'
        ),
        new=("            except Exception:\n                raise\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: services start after one failed to",
        file=R_LAUNCHER,
        old=(
            "                raise RoleAppError.caused(\n"
            '                    f"the service :{entry.id} failed to start", error\n'
            "                ) from error\n"
        ),
        new="                continue\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: a service that fails to start leaves the others running",
        file=R_LAUNCHER,
        old=(
            "        try:\n"
            "            await self._serve(services, running)\n"
            "        except BaseException as failure:\n"
            "            failures.add(failure)\n"
        ),
        new="        await self._serve(services, running)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the failure of a stop is dropped",
        file=R_LAUNCHER,
        old=(
            "                failures.add(\n"
            '                    RoleAppError.caused(f"the service :{service.id} failed to stop", error)\n'
            "                )\n"
        ),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: a service that fails to stop keeps the others running",
        file=R_LAUNCHER,
        old=(
            "                failures.add(\n"
            '                    RoleAppError.caused(f"the service :{service.id} failed to stop", error)\n'
            "                )\n"
        ),
        new=(
            "                failures.add(\n"
            '                    RoleAppError.caused(f"the service :{service.id} failed to stop", error)\n'
            "                )\n"
            "                break\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: a service without a stop function ends the stopping",
        file=R_LAUNCHER,
        old=(
            "            if service.stop is None:\n"
            "                continue\n"
            "            try:\n"
            "                await awaited(service.stop())\n"
            "            except Exception as error:\n"
            "                failures.add(\n"
        ),
        new=(
            "            if service.stop is None:\n"
            "                break\n"
            "            try:\n"
            "                await awaited(service.stop())\n"
            "            except Exception as error:\n"
            "                failures.add(\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: an interrupt of a stop ends the stopping",
        file=R_LAUNCHER,
        old=(
            "            except BaseException as interruption:\n"
            "                failures.add(interruption)\n"
            "            else:\n"
        ),
        new=(
            "            except BaseException as interruption:\n"
            "                failures.add(interruption)\n"
            "                break\n"
            "            else:\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the failure of a release is dropped",
        file=R_LAUNCHER,
        old=(
            "        try:\n"
            "            await locator.aclose()\n"
            "        except BaseException as failure:\n"
            "            failures.add(failure)\n"
        ),
        new=(
            "        try:\n"
            "            await locator.aclose()\n"
            "        except BaseException:\n"
            "            pass\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: nothing is released after a failure of the roles",
        file=R_LAUNCHER,
        old=(
            "        try:\n"
            "            await self._roles(locator, failures)\n"
            "        except BaseException as failure:\n"
            "            failures.add(failure)\n"
        ),
        new="        await self._roles(locator, failures)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the failures of a launch are not raised",
        file=R_LAUNCHER,
        old="        failures.raise_if_any()\n",
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="failures: of several failures the first alone is raised",
        file=R_ERRORS,
        old="    if len(failures) == 1:\n",
        new="    if True:\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="failures: one failure is raised in a group",
        file=R_ERRORS,
        old=("    if len(failures) == 1:\n        return failures[0]\n"),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="failures: an interruption is recorded as a failure",
        file=R_ERRORS,
        old=(
            "        if isinstance(failure, Exception):\n"
            "            self.errors.append(failure)\n"
            "        elif self.interruption is None:\n"
        ),
        new=(
            "        if isinstance(failure, Exception):\n"
            "            self.errors.append(failure)\n"
            "        elif False:\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="failures: the failures win over an interruption",
        file=R_ERRORS,
        old=("        if self.interruption is not None:\n            for error in self.errors:\n"),
        new=(
            "        if self.interruption is not None and not self.errors:\n"
            "            for error in self.errors:\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="failures: an interruption carries no note of what failed as well",
        file=R_ERRORS,
        old='                annotate(self.interruption, f"failed as well: {failure_text(error)}")\n',
        new="                pass\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="failures: the cause of a shutdown comes after the failures of the end",
        file=R_ERRORS,
        old="        self.errors.insert(0, cause)\n",
        new="        self.errors.append(cause)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="failures: the failure of a role has no cause",
        file=R_ERRORS,
        old="        error.__cause__ = cause\n",
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="failures: an error of the library is rendered with its type",
        file=R_ERRORS,
        old=("    if not isinstance(error, DistageError):\n        return error_text(error)\n"),
        new=("    if True:\n        return error_text(error)\n"),
        tests=ROLES_TESTS,
    ),
    # ---- the shutdown initiator ----
    Mutant(
        name="shutdown: the last call of initiate counts",
        file=R_SHUTDOWN,
        old=("            if self._initiated:\n                return\n"),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="shutdown: the cause of a shutdown is dropped",
        file=R_LAUNCHER,
        old=("        if cause is not None:\n            failures.add_cause(cause)\n"),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="shutdown: a cause that is not an Exception is accepted",
        file=R_SHUTDOWN,
        old="        if cause is not None and not _is_error(cause):\n",
        new="        if False:\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="shutdown: a request does not wake the launch",
        file=R_SHUTDOWN,
        old=("            if self._wake is not None:\n                self._wake()\n"),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="shutdown: a request after the end of the launch wakes it",
        file=R_SHUTDOWN,
        old=("            self._wake = None\n            return self._cause\n"),
        new="            return self._cause\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="shutdown: a request without a cause fails the launch",
        file=R_SHUTDOWN,
        old=("            self._initiated = True\n            self._cause = cause\n"),
        new=(
            "            self._initiated = True\n"
            "            self._cause = cause or RuntimeError()\n"
        ),
        tests=ROLES_TESTS,
    ),
    # ---- cancellation and the turns of the event loop ----
    Mutant(
        name="launcher: the event loop gets no turn before a role",
        file=R_LAUNCHER,
        old=('        is handled.\n        """\n        await asyncio.sleep(0)\n'),
        new=('        is handled.\n        """\n        pass\n'),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: the event loop gets no turn before the stopping and the releasing",
        file=R_LAUNCHER,
        old=(
            "        try:\n"
            "            await asyncio.sleep(0)\n"
            "        except BaseException as interruption:\n"
            "            failures.add(interruption)\n"
        ),
        new="        del failures\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: a cancellation while waiting is swallowed",
        file=R_LAUNCHER,
        old=("            if not self.requests.cancellation_stops:\n                raise\n"),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: a signal before a task does not end the launch",
        file=R_LAUNCHER,
        old=(
            "            if self.requests.signal is not None:\n"
            "                raise RoleAppError(\n"
        ),
        new=("            if False:\n                raise RoleAppError(\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="launcher: services go on starting after a signal",
        file=R_LAUNCHER,
        old=(
            "            if self.requests.signal is not None:\n"
            "                # asked to stop while starting: no further service starts, what runs is stopped\n"
            "                break\n"
        ),
        new="",
        tests=ROLES_TESTS,
    ),
    # ---- the activation of the command line ----
    Mutant(
        name="activation: a choice without a value is accepted",
        file=R_ACTIVATION,
        old='        if not separator or axis_name == "" or choice_name == "":\n',
        new='        if not separator or axis_name == "":\n',
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="activation: a choice without an axis is looked up",
        file=R_ACTIVATION,
        old='        if not separator or axis_name == "" or choice_name == "":\n',
        new='        if not separator or choice_name == "":\n',
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="activation: the name of an axis is compared as it is written",
        file=R_ACTIVATION,
        old="        axis = _axis_named(axis_name.lower(), axes)\n",
        new="        axis = _axis_named(axis_name, axes)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="activation: the name that an axis declares is compared as it is declared",
        file=R_ACTIVATION,
        old="    found = [axis for axis in axes if axis.axis_name().lower() == name]\n",
        new="    found = [axis for axis in axes if axis.axis_name() == name]\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="activation: the name of a choice is compared as it is written",
        file=R_ACTIVATION,
        old="    found = [choice for choice in axis if choice.choice_name.lower() == name.lower()]\n",
        new="    found = [choice for choice in axis if choice.choice_name.lower() == name]\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="activation: the name that a choice declares is compared as it is declared",
        file=R_ACTIVATION,
        old="    found = [choice for choice in axis if choice.choice_name.lower() == name.lower()]\n",
        new="    found = [choice for choice in axis if choice.choice_name == name.lower()]\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="activation: of two axes with one name in lower case the first is taken",
        file=R_ACTIVATION,
        old=(
            "    found = [axis for axis in axes if axis.axis_name().lower() == name]\n"
            "    if len(found) == 1:\n"
        ),
        new=(
            "    found = [axis for axis in axes if axis.axis_name().lower() == name]\n"
            "    if found:\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="activation: of two choices of one axis the first wins",
        file=R_ACTIVATION,
        old="    if conflicts:\n",
        new="    if False:\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="activation: the same choice twice is a conflict",
        file=R_ACTIVATION,
        old=("        if choice not in given:\n            given.append(choice)\n"),
        new="        given.append(choice)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="activation: an axis with a choice is reported as open",
        file=R_ACTIVATION,
        old="    return tuple(axis for axis in axes if axis not in chosen)\n",
        new="    return tuple(axes)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="activation: the choices of the command line are ignored",
        file=R_LAUNCHER,
        old="        choices = parse_choices(chosen, self.module.axes())\n",
        new="        choices = parse_choices([], self.module.axes())\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="activation: only the first -u counts",
        file=R_LAUNCHER,
        old="        chosen = [value.value for value in global_parameters.find_values(OPTION_USE)]\n",
        new="        chosen = [value.value for value in global_parameters.find_values(OPTION_USE)][:1]\n",
        tests=ROLES_TESTS,
    ),
    # ---- the log of a launch ----
    Mutant(
        name="log: the level option is ignored",
        file=R_LAUNCHER,
        old="            level=DEFAULT_LEVEL if level is None else parse_level(level.value),\n",
        new="            level=DEFAULT_LEVEL,\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the format option is ignored",
        file=R_LAUNCHER,
        old="            format=LogFormat.TEXT if format is None else parse_format(format.value),\n",
        new="            format=LogFormat.TEXT,\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the name of a level is compared as it is written",
        file=R_LOGS,
        old=("    wanted = text.lower()\n    for name, level in (*_LEVELS, *_LEVEL_ALIASES):\n"),
        new=("    wanted = text\n    for name, level in (*_LEVELS, *_LEVEL_ALIASES):\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: an unknown level means info",
        file=R_LOGS,
        old='    raise RoleAppError(f"unknown log level {quote(text)} (levels: {names})")\n',
        new=("    del names\n    return DEFAULT_LEVEL\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: an unknown format means text",
        file=R_LOGS,
        old='    raise RoleAppError(f"unknown log format {quote(text)} (formats: {names})")\n',
        new=("    del names\n    return LogFormat.TEXT\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: warning is no spelling of a level",
        file=R_LOGS,
        old="    for name, level in (*_LEVELS, *_LEVEL_ALIASES):\n",
        new="    for name, level in _LEVELS:\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: trace is the level of debug",
        file=R_LOGS,
        old='    ("trace", TRACE),\n',
        new='    ("trace", logging.DEBUG),\n',
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the level below debug has no name",
        file=R_LOGS,
        old="    return dict(_LEVEL_NAMES).get(record.levelno, record.levelname)\n",
        new="    return record.levelname\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the json format writes text",
        file=R_LOGS,
        old=("        case LogFormat.JSON:\n            return JsonFormatter()\n"),
        new=("        case LogFormat.JSON:\n            return TextFormatter()\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: a value that JSON cannot express breaks the line",
        file=R_LOGS,
        old=(
            "    try:\n"
            "        return json.dumps(value, allow_nan=False, default=_safe_repr)\n"
            "    except Exception:\n"
            "        return json.dumps(_safe_repr(value))\n"
        ),
        new="    return json.dumps(value, allow_nan=False, default=_safe_repr)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: a float that is not finite is written as JSON does not allow",
        file=R_LOGS,
        old="        return json.dumps(value, allow_nan=False, default=_safe_repr)\n",
        new="        return json.dumps(value, default=_safe_repr)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: an extra field replaces a fixed field of the same name",
        file=R_LOGS,
        old="            entry.setdefault(name, _json_value(value))\n",
        new="            entry[name] = _json_value(value)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the traceback is left out of a JSON line",
        file=R_LOGS,
        old=(
            "        if trace is not None:\n"
            "            entry[_FIELD_EXCEPTION] = json.dumps(trace)\n"
        ),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the extra fields are left out of a text line",
        file=R_LOGS,
        old='            line += f" {name}={_text_value(value)}"\n',
        new="            del name, value\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: a value with a space is not quoted in a text line",
        file=R_LOGS,
        old="    return text if plain else quote(text)\n",
        new="    return text\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: a message whose arguments do not fit stops the log",
        file=R_LOGS,
        old=(
            "    try:\n"
            "        return record.getMessage()\n"
            "    except Exception:\n"
            '        return f"{_safe_repr(record.msg)} % {_safe_repr(record.args)}"\n'
        ),
        new="    return record.getMessage()\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the handlers of the root logger stay beside the one of the launch",
        file=R_LOGS,
        old="            root.handlers = [handler]\n",
        new="            root.addHandler(handler)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the handlers of the root logger are not restored",
        file=R_LOGS,
        old="            root.handlers = list(displaced.handlers)\n",
        new="            pass\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the level of the root logger is not restored",
        file=R_LOGS,
        old="            root.setLevel(displaced.level)\n",
        new="            pass\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the handler of a launch stays on the root logger",
        file=R_LOGS,
        old="        root.removeHandler(handler)\n",
        new="        pass\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the launch that ends first restores the root logger under the others",
        file=R_LOGS,
        old=(
            "            if displaced is not None:\n"
            "                running[0].displaced = displaced\n"
        ),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the root logger has the level of the launch that began last",
        file=R_LOGS,
        old="        root.setLevel(min(each.level for each in (*running, handler)))\n",
        new="        root.setLevel(handler.level)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="log: the handler writes records below the level of its launch",
        file=R_LOGS,
        old="        self.setLevel(level)\n",
        new="        pass\n",
        tests=ROLES_TESTS,
    ),
    # ---- colours and main ----
    Mutant(
        name="colors: NO_COLOR is ignored",
        file=R_LAUNCHER,
        old='    if os.environ.get(_NO_COLOR, "") != "" or os.environ.get(_TERM) == _DUMB_TERMINAL:\n',
        new="    if os.environ.get(_TERM) == _DUMB_TERMINAL:\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="colors: a dumb terminal shows colors",
        file=R_LAUNCHER,
        old='    if os.environ.get(_NO_COLOR, "") != "" or os.environ.get(_TERM) == _DUMB_TERMINAL:\n',
        new='    if os.environ.get(_NO_COLOR, "") != "":\n',
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="colors: an empty NO_COLOR turns colors off",
        file=R_LAUNCHER,
        old='    if os.environ.get(_NO_COLOR, "") != "" or os.environ.get(_TERM) == _DUMB_TERMINAL:\n',
        new="    if os.environ.get(_NO_COLOR) is not None or os.environ.get(_TERM) == _DUMB_TERMINAL:\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="colors: a stream that is no terminal shows colors",
        file=R_LAUNCHER,
        old="    return stream.isatty()\n",
        new="    return True\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="main: a failed launch exits with the status 0",
        file=R_LAUNCHER,
        old="_FAILURE_STATUS: Final = 1\n",
        new="_FAILURE_STATUS: Final = 0\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="main: the error of a failed launch is not printed",
        file=R_LAUNCHER,
        old="            print(failure_text(error), file=sys.stderr)\n",
        new="            pass\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="main: the command line of the process is used although another is given",
        file=R_LAUNCHER,
        old="            asyncio.run(self._launch(sys.argv[1:] if argv is None else argv, config))\n",
        new="            asyncio.run(self._launch(sys.argv[1:], config))\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="main: the handlers of the signals are not put back",
        file=R_LAUNCHER,
        old=(
            "            if handler is not None:\n                signal.signal(number, handler)\n"
        ),
        new="            del number, handler\n",
        tests=ROLES_TESTS,
    ),
    # ---- the bundled roles ----
    Mutant(
        name="bundled: a task with two conditional bindings runs twice",
        file=R_BUNDLED,
        old=("        by_id.setdefault(entry.id, entry)\n    return list(by_id.values())\n"),
        new=(
            '        by_id.setdefault(f"{entry.id} {entry.position}", entry)\n'
            "    return list(by_id.values())\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: the roles run in the order of a set",
        file=R_BUNDLED,
        old="    for entry in sorted(entries, key=lambda entry: entry.position):\n",
        new="    for entry in sorted(entries, key=lambda entry: -entry.position):\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: all-tasks goes on after a task failed",
        file=R_BUNDLED,
        old=(
            "            except Exception as error:\n"
            '                raise RoleAppError.caused(f"task :{entry.id}", error) from error\n'
        ),
        new=("            except Exception:\n                continue\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: all-roles stops its services in the order they started",
        file=R_BUNDLED,
        old="    for service in reversed(running):\n",
        new="    for service in running:\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: all-roles leaves services running when one fails to start",
        file=R_BUNDLED,
        old=("        if failures:\n            await _stop_all(running, failures)\n"),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: all-roles goes on starting after a service failed",
        file=R_BUNDLED,
        old=(
            '                failures.add(RoleAppError.caused(f"service :{entry.id}", error))\n'
            "                break\n"
        ),
        new=(
            '                failures.add(RoleAppError.caused(f"service :{entry.id}", error))\n'
            "                continue\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: the failure of a start in all-roles is dropped",
        file=R_BUNDLED,
        old=("            await _stop_all(running, failures)\n        failures.raise_if_any()\n"),
        new="            await _stop_all(running, failures)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: the failure of a stop in all-roles is dropped",
        file=R_BUNDLED,
        old=(
            "            await _stop_all(running, stopping)\n            stopping.raise_if_any()\n"
        ),
        new="            await _stop_all(running, stopping)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: a service that fails to stop keeps the others of all-roles running",
        file=R_BUNDLED,
        old=(
            '            failures.add(RoleAppError.caused(f"service :{service.id}", error))\n'
            "        except BaseException as stop:\n"
        ),
        new=(
            '            failures.add(RoleAppError.caused(f"service :{service.id}", error))\n'
            "            break\n"
            "        except BaseException as stop:\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: the help goes to the standard output whatever the launch was given",
        file=R_BUNDLED,
        old="        print(cli.make_docs(self._schema, colors=self._output.colors), file=self._output.stream)\n",
        new="        print(cli.make_docs(self._schema, colors=self._output.colors))\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: the help is written with colors whatever the stream shows",
        file=R_BUNDLED,
        old="        print(cli.make_docs(self._schema, colors=self._output.colors), file=self._output.stream)\n",
        new="        print(cli.make_docs(self._schema, colors=True), file=self._output.stream)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: the help lists no roles",
        file=R_LAUNCHER,
        old="            tuple(role.descriptor.schema() for role in available),\n",
        new="            (),\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: the help does not list the choices of the axes",
        file=R_LAUNCHER,
        old=("        if axes:\n            notes += "),
        new=("        if False:\n            notes += "),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: the help names the launcher instead of the application",
        file=R_LAUNCHER,
        old="        program = _DEFAULT_PROGRAM if self.name is None else self.name\n",
        new="        program = _DEFAULT_PROGRAM\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: the help leaves out the version of the application",
        file=R_LAUNCHER,
        old='            title = self.name if self.version is None else f"{self.name} {self.version}"\n',
        new="            title = self.name\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: the help does not list the options of the application",
        file=R_LAUNCHER,
        old="            cli.GlobalArgsSchema(parser=self._all_options(), doc=doc, notes=notes),\n",
        new="            cli.GlobalArgsSchema(parser=LAUNCHER_OPTIONS, doc=doc, notes=notes),\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="bundled: a bundled role has the position of its caller",
        file=R_BUNDLED,
        old="        origin_of(role.start),\n",
        new="        Origin.of_caller(),\n",
        tests=ROLES_TESTS,
    ),
    # ---- the wiring check ----
    Mutant(
        name="check: an empty selection selects no role",
        file=R_CHECK,
        old="    tokens = selection.split() or [_ALL]\n",
        new=(
            "    tokens = selection.split()\n"
            "    if not tokens:\n"
            "        raise _invalid(selection)\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: the roles that a selection excludes are checked",
        file=R_CHECK,
        old="    selected = tuple(role for role in available if (role.descriptor.id in named) != excluding)\n",
        new=(
            "    selected = tuple(\n"
            "        role for role in available if excluding or role.descriptor.id in named\n"
            "    )\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: a selection by name selects every role",
        file=R_CHECK,
        old="    selected = tuple(role for role in available if (role.descriptor.id in named) != excluding)\n",
        new=(
            "    selected = tuple(\n"
            "        role for role in available if not excluding or role.descriptor.id not in named\n"
            "    )\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: an unknown role in a selection is ignored",
        file=R_CHECK,
        old="    if unknown:\n",
        new="    if False:\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: a selection that leaves no role passes on",
        file=R_CHECK,
        old="    if not selected:\n",
        new="    if False:\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: a name after the asterisk needs no dash",
        file=R_CHECK,
        old="        if any(not token.startswith(_EXCLUDED) or token == _EXCLUDED for token in tokens[1:]):\n",
        new="        if any(token == _EXCLUDED for token in tokens[1:]):\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: a dash in a selection by name is part of the name",
        file=R_CHECK,
        old="        if any(token.startswith(_EXCLUDED) or token == _ALL for token in tokens):\n",
        new="        if any(token == _ALL for token in tokens):\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: a role cannot be written with its colon",
        file=R_CHECK,
        old="        named = [token.removeprefix(_ROLE_PREFIX) for token in tokens]\n",
        new="        named = list(tokens)\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: the excluded activations are ignored",
        file=R_LAUNCHER,
        old="            exclude=exclusions,\n",
        new="            exclude=(),\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: an exclusion of several choices forbids each of them",
        file=R_CHECK,
        old="            exclusions.append(parse_choices(points, axes))\n",
        new="            exclusions.extend((choice,) for choice in parse_choices(points, axes))\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: an empty part of the exclusions is an exclusion",
        file=R_CHECK,
        old=("        if not points:\n            continue\n"),
        new="",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: a faulty exclusion is raised as an error of a launch",
        file=R_CHECK,
        old=(
            "        except RoleAppError as error:\n"
            '            raise _refused(f"the excluded activation {quote(part.strip())}: {error}") from error\n'
        ),
        new=("        except RoleAppError:\n            raise\n"),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: the provided keys are dropped",
        file=R_LAUNCHER,
        old="            provided=provided,\n",
        new="            provided=(),\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: the budget is dropped",
        file=R_LAUNCHER,
        old="            budget=budget,\n",
        new="            budget=None,\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: allow_unused is dropped",
        file=R_LAUNCHER,
        old="            allow_unused=allow_unused,\n",
        new="            allow_unused=False,\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: every role is a root whatever the selection",
        file=R_LAUNCHER,
        old=(
            "        roots = Roots.target(*(role.key for role in selected))\n"
            "        return Injector().verify(\n"
        ),
        new=(
            "        roots = Roots.target(*(role.key for role in available))\n"
            "        return Injector().verify(\n"
        ),
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="check: the default activation restricts the check",
        file=R_LAUNCHER,
        old="            PlannerInput([module], roots),\n",
        new="            PlannerInput([module], roots, self.default_activation),\n",
        tests=ROLES_TESTS,
    ),
    Mutant(
        name="shutdown: a cause that is given while the application stops does not count",
        file=R_LAUNCHER,
        old=(
            "        await self._deliver_pending(failures)\n"
            "        try:\n"
            "            await locator.aclose()\n"
            "        except BaseException as failure:\n"
            "            failures.add(failure)\n"
            '        _log.info("Application finished")\n'
            "        # read last: a cause that is given while the application is stopped counts as well\n"
            "        cause = prepared.shutdown.end()\n"
        ),
        new=(
            "        cause = prepared.shutdown.end()\n"
            "        await self._deliver_pending(failures)\n"
            "        try:\n"
            "            await locator.aclose()\n"
            "        except BaseException as failure:\n"
            "            failures.add(failure)\n"
            '        _log.info("Application finished")\n'
        ),
        tests=ROLES_TESTS,
    ),
)

MUTANTS: Final[tuple[Mutant, ...]] = (
    *SOLVER_MUTANTS,
    *CLI_MUTANTS,
    *DEFINITION_MUTANTS,
    *PLANNING_MUTANTS,
    *REPORT_MUTANTS,
    *PROVISION_MUTANTS,
    *ROLES_MUTANTS,
)
