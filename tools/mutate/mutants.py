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

# the tests of the solver, with the replay of the answers of upstream
SOLVER_TESTS: Final = ("tests/solver", "tests/conformance/test_replay.py")
# the tests of the definition layer
DEFINITION_TESTS: Final = ("tests/definition", "tests/mutants_found/test_definition.py")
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

MUTANTS: Final[tuple[Mutant, ...]] = (*SOLVER_MUTANTS, *CLI_MUTANTS, *DEFINITION_MUTANTS)
