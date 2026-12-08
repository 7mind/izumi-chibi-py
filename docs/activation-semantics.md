# Activation semantics

This is the specification of how a plan is chosen from a module. It is implemented in the package
`izumi.distage._solver` and nowhere else: no other code compares tags with an activation. The
Scala implementation of distage is the authority; the section "Conformance" says how far the
agreement has been checked, and "Differences from upstream" lists the places where this port
decides otherwise on purpose. The solver is a port of the solver of
[Gore](https://github.com/7mind/gore), the Go port of distage, with three extensions that Gore
does not have: optional dependencies, optional roots and weak references in sets.

## Terms

An **axis** is a subclass of `Axis`; its members are its **choices**, and the list is closed. An
**activation** gives a choice to some axes; it is **complete** when it gives one to every axis and
**partial** otherwise. A binding carries **tags**: a conjunction of choices, at most one per axis.

Under an activation the tags of a binding are in one of three states:

| State | Meaning |
| --- | --- |
| contradicted | the axis of some tag has another choice |
| satisfied | the axis of every tag has that tag's choice |
| undetermined | nothing contradicts, and the axis of some tag has no choice |

An untagged binding is always satisfied. Under a complete activation nothing is undetermined.

## Selecting the definition of a key

Take the definitions of the key (its `make` bindings) and drop the contradicted ones.

1. None is left: the key is **unbound** (see "Unbound keys").
2. One is left: it is selected, even when it is undetermined.
3. Several are left: a binding is selected if its tags strictly include the tags of every other
   remaining binding **and** it is satisfied. Otherwise the bindings **conflict** and planning fails.

The consequences below are the cases that upstream tests use. The block is executed by the tests
of this repository, and the table after it is what it prints. Each binding is written as its
tags, and binds the key to the text of its tags.

```python
import enum

from izumi.distage import Activation, Axis, Injector, ModuleDef, PlannerInput, PlanningError, Roots


class Repo(Axis):
    Prod = enum.auto()
    Dummy = enum.auto()


class Mode(Axis):
    Prod = enum.auto()
    Test = enum.auto()


class Style(Axis):
    Caps = enum.auto()
    Normal = enum.auto()


class A(Axis):
    One = enum.auto()
    Two = enum.auto()


class B(Axis):
    One = enum.auto()
    Two = enum.auto()


def tags_text(tags: tuple[Axis, ...]) -> str:
    return ", ".join(str(tag) for tag in tags) or "untagged"


def outcome(bindings: list[tuple[Axis, ...]], activation: Activation) -> str:
    """Bind `str` once per tuple of tags, to the text of the tags, and plan it."""
    module = ModuleDef()
    for tags in bindings:
        module.make(str).tagged(*tags).using().value(tags_text(tags))
    injector = Injector()
    try:
        plan = injector.plan(PlannerInput([module], Roots.target(str), activation))
    except PlanningError as error:
        return str(error.issues[0].kind)
    with injector.produce(plan) as locator:
        return f"selects {locator.get(str)}"


default_and_prod: list[tuple[Axis, ...]] = [(), (Repo.Prod,)]
two_tags: list[tuple[Axis, ...]] = [(Repo.Prod, Mode.Prod)]
chain: list[tuple[Axis, ...]] = [(Mode.Test,), (Mode.Prod,), (Mode.Prod, Style.Caps)]
square: list[tuple[Axis, ...]] = [(A.One,), (A.Two,), (B.One,), (B.Two,)]
cases = [
    (default_and_prod, Activation(Repo.Prod)),
    (default_and_prod, Activation(Repo.Dummy)),
    (default_and_prod, Activation()),
    (two_tags, Activation()),
    (two_tags, Activation(Repo.Prod)),
    (two_tags, Activation(Repo.Dummy)),
    (chain, Activation(Mode.Prod, Style.Caps)),
    (chain, Activation(Mode.Prod, Style.Normal)),
    (chain, Activation(Style.Normal)),
    (square, Activation(A.Two, B.Two)),
    ([(), ()], Activation(Repo.Prod)),
]
print(f"{'bindings of the key':<50} {'activation':<24} outcome")
for bindings, activation in cases:
    listed = "; ".join(f"{{{tags_text(tags)}}}" for tags in bindings)
    print(f"{listed:<50} {activation!s:<24} {outcome(bindings, activation)}")
```

<!-- output -->
```text
bindings of the key                                activation               outcome
{untagged}; {repo:prod}                            repo:prod                selects repo:prod
{untagged}; {repo:prod}                            repo:dummy               selects untagged
{untagged}; {repo:prod}                            (empty)                  conflicting bindings
{repo:prod, mode:prod}                             (empty)                  selects repo:prod, mode:prod
{repo:prod, mode:prod}                             repo:prod                selects repo:prod, mode:prod
{repo:prod, mode:prod}                             repo:dummy               missing binding
{mode:test}; {mode:prod}; {mode:prod, style:caps}  mode:prod, style:caps    selects mode:prod, style:caps
{mode:test}; {mode:prod}; {mode:prod, style:caps}  mode:prod, style:normal  selects mode:prod
{mode:test}; {mode:prod}; {mode:prod, style:caps}  style:normal             conflicting bindings
{a:one}; {a:two}; {b:one}; {b:two}                 a:two, b:two             conflicting bindings
{untagged}; {untagged}                             repo:prod                conflicting bindings
```

Rule 3 gives the first three rows: beside an untagged default, the tagged binding wins when it is
satisfied; when it is contradicted the default is alone; and with the axis open the tagged binding
is neither dropped nor satisfied, so the two conflict. Rule 2 gives the next two rows: a sole
binding is selected whatever is still open. Contradicted, it leaves the key unbound, and the key
is a required root here. In the chain, `{mode:prod, style:caps}` includes `{mode:prod}` and wins
when it is satisfied. Under `mode:prod, style:normal` it is contradicted, and so is `{mode:test}`,
which leaves `{mode:prod}` alone. Under `style:normal` with `mode` open, `{mode:test}` and
`{mode:prod}` remain and neither includes the other. In the square, two bindings are satisfied and
neither includes the other.

Counting tags is not this rule: `{a:one, b:one}` does not beat `{c:one}`. Filtering by the
activation and expecting one survivor is not this rule either: it loses the default beside a more
specific binding.

## Sets and modifications

A set key (declared with `many`) is always bound. Each of its element bindings is examined on its
own:

| State of the element | Outcome |
| --- | --- |
| satisfied | a member |
| contradicted | not a member |
| undetermined | planning fails (`condition on an unset axis`) |

A modification (`modify(T).by(...)`) is applied to the selected definition of its key under the
same table: applied, dropped, or planning fails. Modifications are applied in the order in which
they were defined; elements are constructed in that order too. A modification whose key has no
selected definition is an error (`modification without a binding`).

## Weak references

`many(T).weak(K)` adds an element that refers to the component of another key and creates no
dependency on it.

- Its tags are judged like those of any element: contradicted, it is not a member; undetermined,
  the set fails; satisfied, it is a **candidate**.
- A candidate is a **member** if and only if its target has a component in the plan for another
  reason: after the roots have been resolved without following any weak reference, the target is
  bound, imported or stands in through a fallback. A weak reference never makes its target reached.
- A retained weak reference orders the set after its target, and it is an edge for cycles: if the
  target depends on the set through selected bindings, planning fails with a dependency cycle.

```python
from izumi.distage import DIKey, Injector, ModuleDef, PlannerInput, Roots


class Plugin:
    def __init__(self, name: str) -> None:
        self.name = name


module = ModuleDef()
module.make(Plugin).named("audit").using().value(Plugin("audit"))
module.make(Plugin).named("metrics").using().value(Plugin("metrics"))
module.many(Plugin).weak(Plugin, "audit").weak(Plugin, "metrics")

injector = Injector()
for roots in (
    Roots.target(set[Plugin]),
    Roots.target(set[Plugin], DIKey.of(Plugin, "audit")),
    Roots.everything(),
):
    with injector.produce(injector.plan(PlannerInput([module], roots))) as locator:
        print(f"{roots}: {sorted(plugin.name for plugin in locator.get(set[Plugin]))}")
```

<!-- output -->
```text
set[Plugin]: []
set[Plugin], Plugin@audit: ['audit']
everything: ['audit', 'metrics']
```

## Optional dependencies

A dependency is **required** or **optional**. A parameter is optional when its type is `X | None`
(or `Optional[X]`) or when it has a default; its key is the key of `X`.

A key is **required-reached** when a root names it as required, a selected binding of a reached
key depends on it as required, or a required-reached key delegates to it through its fallback. A
key that is reached only otherwise is **optionally reached**.

- An unbound key that is required-reached is a failure: `missing binding`.
- An unbound key that is only optionally reached is **absent**: it is not in the plan and it is
  not an issue. Whoever depends on it optionally goes without it: the parameter receives its
  default, or `None`.
- A key that delegates to a key that turns out absent is itself absent.
- Every other outcome is independent of how the key was reached: a conflict, an undetermined
  element or modification, and a modification without a binding are failures also when the key
  is only optionally reached.
- An optional dependency on a key that has a selectable binding is a dependency like any other:
  the component is constructed first and passed.

The path that a `missing binding` issue shows leads through an edge that requires the key, not
through an optional one that happened to reach it first.

## Reachability

Resolution starts at the roots. The dependencies of a key are those of its selected definition, of
its applied modifications and of its member elements; only keys reached this way are resolved. A
conflict, an undetermined element or a missing binding on a key that is not reached is not an error
and is not looked at.

Planning does not stop at the first failure: a failed key is recorded, its dependencies are not
followed, and everything reached through other bindings is still resolved.

If the selected bindings depend on each other in a circle, planning fails and reports the circle.

## Roots

`Roots.target(...)` names keys as **required** roots: a root that is unbound is a
`missing binding`.

`Roots.everything()`, the default of `PlannerInput`, makes every key of the module an **optional**
root: every key that has a `make` binding or is declared as a set, in the module itself and not in
the modules of its subcontexts. A key whose bindings the activation all contradicts is absent, and
that is not a failure; a conflict among its bindings is. So

- under `Roots.everything()` a module that binds a key only under `repo:prod` plans under
  `repo:dummy`, without that key;
- under `Roots.everything()` a conflict among the bindings of any key of the module, under the
  activation at hand, is a failure, also when no other binding needs that key;
- a key that something requires is a `missing binding` whether or not it is also an optional root.

`Injector.produce_run(input, fn)` adds the parameters of `fn` to the roots of `input`: a required
parameter as a required root, an optional one as an optional root. An unnamed `logging.Logger` for
whose key no binding is available (see "Unbound keys") is not added: it is the logger of `fn`.

## Unbound keys

A reached key without a selectable definition is resolved in this order:

1. if it has a **fallback** key, that key stands in for it. A subcontext is planned as a nested
   scope whose keys fall back to the keys of the enclosing scope;
2. else, if it is **provided** from outside (the parent locator of the injector has it, or the
   caller of `verify` declared it), it is an import;
3. else it is absent if it is only optionally reached, and otherwise planning fails with a missing
   binding, and the error carries the path from a root.

Two kinds of parameter never reach this point. An unnamed `logging.Logger` for whose key no
binding is available is not a dependency: the planner gives it the logger of its consumer. A
parameter of a factory's constructor for whose key no binding is available is not a dependency
either: it is an argument of `Factory.create`. "Available" means that a `make` binding, a set
declaration or an element of the key exists in the scope or in an enclosing one, whatever its
tags, or that the key is a local dependency or the own key of an enclosing subcontext, or that the
surroundings provide it. It does not depend on the activation: which parameters of a factory are
assisted is the same under every activation. The other side of that: once a binding of the key is
available, the parameter is a dependency under every activation, and where the activation
contradicts every such binding it is a missing binding (or absent, if the parameter is optional),
not a logger of the consumer and not an argument of `create`. A dependency that a functoid has
through `add_dependency` is never assisted.

## Subcontexts

The binding of a subcontext carries a module of its own. That module is planned with the module
around it, under the same activation, as a **scope**: a second set of keys with the same rules.

- The binding of the subcontext depends on what a run needs in the end: the key of its result.
- A key of the scope is resolved among the bindings of the module of the subcontext.
- A key of the scope without a binding there **falls back** to the same key of the enclosing scope.
  Whatever is reached that way is a dependency of the subcontext in the enclosing module: it is
  constructed once, before the subcontext, and shared by all runs.
- Two kinds of key do not fall back. A **local dependency** without a binding in the module of
  the subcontext is supplied by the caller of every run and is never looked for outside. The
  **key of the subcontext itself** is available inside, so a component of a run can start further
  runs; otherwise the subcontext would depend on itself.
- A binding in the module of the subcontext comes first, also for a key that is declared as a
  local dependency: the run then uses the binding, and a value that the caller provides for that
  key is not used. The same holds for a provided value that the plan of the run does not reach.

Scopes nest. Verification needs nothing more: a fallback is an edge like any other, so failures
inside a subcontext, unused bindings there and cycles through it are found by the same pass. A
module that serves several subcontexts is a scope in each of them; a binding of it is unused only
if none of them selects it.

The six tests of upstream's `SubcontextTest` that do not concern effect types are transcribed in
`tests/planner/test_subcontexts.py` and `tests/provision/test_subcontexts.py`. The recorded corpus
does not cover subcontexts.

## Partial activations

Planning under a partial activation is legitimate, and two facts about it hold. They are checked by
`test_completing_an_activation_preserves_a_successful_plan` and its extended form in
`tests/solver/test_extensions.py`.

- Completing an activation under which planning succeeded never gives a key another binding and
  never reaches a new key. The only possible change: a definition that was selected by rule 2 while
  undetermined becomes contradicted, and its key becomes unbound, which is a missing binding, or,
  where every dependency on it is optional, an absence.
- So when no selected definition is undetermined, the plan is the plan of every completion.

"Planning succeeds under every complete activation" and "planning succeeds under this partial
activation" are different properties and neither implies the other. The verifier checks the first.

## Verification

Verification answers one question without constructing anything: does planning the roots succeed
under **every permitted complete activation**? The activations are all combinations of the choices
of the axes that the bindings, the activation of the input and the exclusions mention. The choices
of an axis are the members of its class, whether or not a binding mentions them. An **exclusion**
is a conjunction of choices; a complete activation that has all the choices of some exclusion is
not permitted. The activation of the input restricts in the same way: on each of its axes, every
other choice is excluded.

A verification that runs to the end is exact about planning failures: it reports a failure if
and only if planning under some permitted complete activation fails that way, and
`test_verification_agrees_with_planning_under_every_permitted_activation` compares the two on
random problems, with cycles, exclusions, provided keys, fallbacks, optional dependencies,
optional roots and weak references. `Report.ok` is a stronger statement than "no failures": it is
also false when a binding is unused and unused bindings are not allowed, and when the budget was
exhausted, in which case nothing is proved.

### Method

The activations are not enumerated. For every key the verifier keeps the **partial** activations
under which planning reaches the key, each with a flag that says whether the key is required
there, starting with the empty activation for the roots. To examine a key under a partial
activation it applies the selection rule; when the tags of some binding of the key are
undetermined, it examines the key under each choice of that axis instead. Otherwise the outcome is
the same for every completion, and the dependencies of what was selected are reached under the
same partial activation, as required or as optional according to the dependency. A partial
activation that a more general one of the same key covers is dropped (an optional entry does not
cover a required one), and keys are taken in dependency order so that the general ones arrive
first. A partial activation is thus refined only on the axes that the bindings on the way actually
test.

An unbound key is a failure under an entry that requires it, and nothing under an optional one.

Exclusions need care in one place. A partial activation is skipped when one exclusion forbids all
its completions. Several exclusions can forbid all of them only together; that is found by looking
for a permitted completion before anything is concluded, and without one nothing is concluded:
neither a failure nor that the dependencies are reached.

A weak reference does not propagate reachability. A cycle in the union of all possible
dependencies, weak references included, is a failure only if one activation selects all its edges.
After the pass above, the keys that can depend on each other at all are searched depth first under
the partial activations that reach them, refining as before; a weak reference is followed only
where its target is reached under every permitted completion of the activation at hand; a key met
again on the current path closes a cycle.

The work is counted in pairs of a key and a partial activation. A module can be built on which
their number explodes, so there is a budget; when it is exhausted the verdict is **incomplete**,
which is not a success.

### What is reported

- Every distinct **failure** once: a missing binding, a conflict, a condition on an unset axis, a
  modification of a key that nothing makes, or a cycle. It comes with the partial activation under
  which it was first found (`under`), the number of partial activations under which it was found
  (`regions`), and a **counterexample**: one permitted complete activation under which planning
  fails that way.
- The bindings that are **never selected although they could be**: the key is reached under some
  permitted activation, some permitted activation satisfies the tags of the binding, and no
  permitted activation selects it. Typical cases are a default beside bindings for every choice of
  an axis, and a binding whose tags never hold where its key is needed. A binding whose tags the
  exclusions forbid is not reported, and neither are the bindings of keys that the roots never
  reach, nor weak references. By default an unused binding fails verification; `allow_unused=True`
  turns the check into a listing.

### The upstream verifier

Upstream's `PlanVerifier` checks axes one at a time and takes the choices of an axis from the tags
it sees. Gore recorded the answers of the upstream verifier and of the upstream planner for four
small modules on which the two disagree (distage-core 1.2.25, no exclusions); the inputs and the
answers are in Gore's repository (`internal/conformance/oracle/verifier-repro.in` and `.out`) and
are not copied here:

| Module | Upstream verifier | Upstream planner |
| --- | --- | --- |
| `k` under `{x0:v1, x2:v1}` and under `{x0:v0}` | passes | under `x0:v1, x2:v0` the key is left unbound |
| `k` under `{x0:v1, x1:v0}` and under `{x0:v0, x1:v1}` | passes | unbound under `x0:v0, x1:v0` and `x0:v1, x1:v1` |
| `k` untagged and under `{repo:prod}`; `dummy` occurs nowhere | fails: the default is shadowed | under `repo:dummy` the default is selected |
| the same, with `repo:dummy` on a binding of an unrelated key | passes | the same |

The transcribed expectations of upstream's `PlanVerifierTest` are in
`test_verification_of_the_modules_of_the_upstream_verifier_tests` (`tests/solver/test_verify.py`),
with the upstream verdict beside each; the cases of the second and third row are
`test_a_product_of_two_axes_that_is_not_covered_is_found` and
`test_declared_choices_keep_a_default_alive`.

## Conformance

`tests/conformance/corpus/distage-1.2.25.txt.gz` holds 56,459 questions and the answers of
`io.7mind.izumi:distage-core_2.13:1.2.25`: 4,000 random modules, each planned under every partial
activation of its axes (39,184 of the questions use a partial activation). The file was recorded
by Gore and is copied from its commit `742f5dd` unchanged; a test compares its SHA-256. Two tests
replay it without a JVM, `tests/conformance/test_replay.py` against the solver and
`tests/planner/test_corpus.py` through `ModuleDef` and `Injector.plan`:

| | Cases |
| --- | --- |
| same verdict, same definition per key, same modifications, same set members, same unbound keys | 52,885 |
| upstream refuses for the module-wide reason below, this port plans | 3,574 |
| any other difference | 0 |

Both tests assert the three numbers, and the second also asserts that no provider ran.

The modules have up to 10 keys and 4 axes of 2 or 3 choices; they contain definitions, set elements
and modifications, and no cycles. The corpus says nothing about cycles, subcontexts, modules with
elements that share an implementation, or modifications of a key that can lose its definition: the
port defines those differently or upstream handles them by other means. It says nothing either
about what this port adds: optional dependencies, optional roots, weak references and automatic
loggers have no recorded upstream answers and are checked by the oracle test and by directed tests
(`tests/solver/test_extensions.py`).

In the 3,574 cases the corpus cannot show whether upstream would also have failed for a reason this
port agrees with; the refusal hides it.

The corpus is recorded in Gore's repository, with scala-cli; see
[upstream-reference.md](upstream-reference.md).

## Differences from upstream

| | Upstream | Here | Reason |
| --- | --- | --- | --- |
| 1 | A set element or a modification on an unset axis fails planning wherever it is in the module | Only when its key is reached | A module should not fail on a branch the roots do not use |
| 2 | An unbound key becomes an import; the failure comes at provisioning | A planning error, unless the key is provided, has a fallback, or is only optionally reached | The planner knows the parent locator |
| 3 | Two set elements with one implementation are one element; if both are active, planning fails | Every element binding is an element | A binding is identified by its definition, as in Gore |
| 4 | Modifications are applied in an unspecified order | In the order of definition | Determinism |
| 5 | A modification without a definition is planned into a degenerate chain | A planning error | The upstream result refers to itself |
| 6 | Cycles are resolved with proxies | A planning error | A cycle among constructors is usually a mistake that a factory or a subcontext expresses better |
| 7 | The choices of an axis are those that tags mention | The members of the axis class | A choice nobody mentions is still a configuration |
| 8 | The verifier checks each axis on its own | Exact: the verdict of planning under every permitted complete activation | The first two modules of the table under "The upstream verifier" |
| 9 | A shadowed binding is a verification failure; so is a binding on an axis that is not saturated | One notion: a binding that is never selected although it could be | Both upstream checks approximate it |
