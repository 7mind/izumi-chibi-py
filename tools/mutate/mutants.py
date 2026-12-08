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

# the tests of the solver, with the replay of the answers of upstream
SOLVER_TESTS: Final = ("tests/solver", "tests/conformance/test_replay.py")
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

MUTANTS: Final[tuple[Mutant, ...]] = (*SOLVER_MUTANTS, *CLI_MUTANTS)
