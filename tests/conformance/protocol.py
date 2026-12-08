"""
The line protocol of the Scala driver that recorded the corpus, and the corpus itself. Test
support.

Tokens are separated by one space and "-" is the empty list.

    MODEL <id>
    SET <key>
    BIND <id> <key> <tags> <deps>
    MUT <id> <key> <tags> <deps>
    SETEL <id> <impl> <setkey> <tags> <deps>
    ROOTS <keys>
    ACT <id> <points>
    VERIFY <id> <excluded conjunctions>
    END

and the answers, one line per ACT and VERIFY:

    PLAN <model> <act> OK calls=<key>=<id>+<id>;... sets=<key>=[<id>+<id>];... imports=<key>,...
    PLAN <model> <act> ERR <error classes>
    VER <model> <verify> OK | FAIL <issue>@<key>;...
"""

import gzip
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import assert_never

from izumi.distage._solver import Activation as SolverActivation
from izumi.distage._solver import IssueKind, Solution, Status
from izumi.distage._solver.problem import State, evaluate
from tests.conformance.model import (
    Activation,
    Bind,
    BindKind,
    Model,
    Point,
    Translation,
    activation_text,
    declare,
)

CORPUS = Path(__file__).parent / "corpus" / "distage-1.2.25.txt.gz"
"""The answers of distage-core 1.2.25, recorded by the Go port of distage."""

UPSTREAM_REFUSES = "ERR"


def _tags_text(tags: tuple[Point, ...]) -> str:
    return ",".join(sorted(str(tag) for tag in tags)) if tags else "-"


def _list_text(items: Iterable[str]) -> str:
    return ",".join(items) or "-"


def protocol(model: Model, activations: list[Activation]) -> str:
    """Renders the model and the requests to plan it."""
    lines = [f"MODEL {model.id}"]
    lines.extend(f"SET {name}" for name in model.sets)
    for bind in model.binds:
        rest = f"{_tags_text(bind.tags)} {_list_text(bind.deps)}"
        match bind.kind:
            case BindKind.PLAIN:
                lines.append(f"BIND {bind.id} {bind.key} {rest}")
            case BindKind.MUTATOR:
                lines.append(f"MUT {bind.id} {bind.key} {rest}")
            case BindKind.SET_ELEMENT:
                # every element has an implementation of its own
                lines.append(f"SETEL {bind.id} {bind.id} {bind.key} {rest}")
            case _:
                assert_never(bind.kind)
    lines.append(f"ROOTS {_list_text(model.roots)}")
    lines.extend(
        f"ACT a{at} {activation_text(activation)}" for at, activation in enumerate(activations)
    )
    lines.append("END")
    return "\n".join(lines) + "\n"


@dataclass(frozen=True, slots=True)
class Case:
    """One recorded answer of the upstream planner."""

    model: Model
    act_id: str
    activation: Activation
    upstream: str
    """`UPSTREAM_REFUSES` or the "OK calls=... sets=... imports=..." line."""


@dataclass(frozen=True, slots=True)
class Corpus:
    """A recorded run of the driver."""

    header: list[str]
    models: list[Model]
    cases: list[Case]


def _parse_list(text: str) -> tuple[str, ...]:
    return () if text == "-" else tuple(text.split(","))


def _parse_points(text: str) -> tuple[Point, ...]:
    points: list[Point] = []
    for item in _parse_list(text):
        axis, colon, value = item.partition(":")
        if not colon:
            raise ValueError(f"bad point {item!r}")
        points.append(Point(axis, value))
    return tuple(points)


def parse_corpus(lines: Iterable[str]) -> Corpus:
    """
    Reads a corpus: comment lines, then "== INPUT" with the protocol text, then "== OUTPUT" with
    the answers. Raises `ValueError` for what it cannot represent.
    """
    header: list[str] = []
    models: list[Model] = []
    pending: list[tuple[Model, str, Activation]] = []
    answers: dict[tuple[str, str], str] = {}
    current: Model | None = None
    section = ""
    for number, raw in enumerate(lines, start=1):
        line = raw.rstrip("\n")
        try:
            if line == "":
                continue
            if line.startswith("#"):
                header.append(line.removeprefix("#").strip())
            elif line.startswith("== "):
                section = line.removeprefix("== ")
            elif section == "INPUT":
                current = _parse_input(line, current, models, pending)
            elif section == "OUTPUT":
                _parse_answer(line, answers)
            else:
                raise ValueError(f"line outside a section: {line!r}")
        except ValueError as error:
            raise ValueError(f"corpus line {number}: {error}") from error
    cases: list[Case] = []
    for model, act_id, activation in pending:
        if (model.id, act_id) not in answers:
            raise ValueError(f"no answer for model {model.id} activation {act_id}")
        cases.append(Case(model, act_id, activation, answers[(model.id, act_id)]))
    return Corpus(header, models, cases)


def _parse_input(
    line: str,
    current: Model | None,
    models: list[Model],
    pending: list[tuple[Model, str, Activation]],
) -> Model | None:
    """Reads one line of the input section and returns the model that the next line belongs to."""
    fields = line.split(" ")
    match fields:
        case ["MODEL", model_id]:
            model = Model(id=model_id, axes={}, sets=[], binds=[], roots=[])
            models.append(model)
            return model
        case _ if current is None:
            raise ValueError(f"{fields[0]} outside a model")
        case ["SET", name]:
            current.sets.append(name)
        case ["BIND", bind_id, key, tags, deps]:
            _add_bind(
                current, Bind(bind_id, BindKind.PLAIN, key, _parse_points(tags), _parse_list(deps))
            )
        case ["MUT", bind_id, key, tags, deps]:
            _add_bind(
                current,
                Bind(bind_id, BindKind.MUTATOR, key, _parse_points(tags), _parse_list(deps)),
            )
        case ["SETEL", bind_id, implementation, key, tags, deps]:
            if implementation != bind_id:
                raise ValueError(
                    f"element {bind_id} shares the implementation {implementation}: "
                    "not representable here"
                )
            _add_bind(
                current,
                Bind(bind_id, BindKind.SET_ELEMENT, key, _parse_points(tags), _parse_list(deps)),
            )
        case ["ROOTS", roots]:
            current.roots[:] = _parse_list(roots)
        case ["ACT", act_id, points]:
            activation = {point.axis: point.value for point in _parse_points(points)}
            pending.append((current, act_id, activation))
        case ["VERIFY", _, _]:
            pass  # answers of the upstream verifier are not conformance targets
        case ["END"]:
            return None
        case _:
            raise ValueError(f"unexpected input line {line!r}")
    return current


def _add_bind(model: Model, bind: Bind) -> None:
    for tag in bind.tags:
        declare(model, tag.axis, tag.value)
    model.binds.append(bind)


def _parse_answer(line: str, answers: dict[tuple[str, str], str]) -> None:
    if line.startswith("VER "):
        return
    parts = line.split(" ", 3)
    if parts[0] != "PLAN" or len(parts) != 4:
        raise ValueError(f"unexpected answer {line!r}")
    answer = parts[3]
    if answer.startswith("ERR"):
        answer = UPSTREAM_REFUSES
    elif not answer.startswith("OK "):
        raise ValueError(f"the driver neither planned nor refused: {line!r}")
    answers[(parts[1], parts[2])] = answer


def load_corpus() -> Corpus:
    """Reads the corpus recorded from distage-core 1.2.25."""
    with gzip.open(CORPUS, mode="rt", encoding="utf-8") as lines:
        return parse_corpus(lines)


def upstream_view(model: Model, translation: Translation, solution: Solution) -> str:
    """
    Renders a solution the way the driver prints an upstream plan, so that the two can be compared
    as strings.

    Upstream turns a reached key without a binding into an import and still returns a plan; here
    that is a MISSING issue. Every other issue corresponds to an upstream error.
    """
    missing: set[int] = set()
    for issue in solution.issues:
        if issue.kind is not IssueKind.MISSING:
            return UPSTREAM_REFUSES
        missing.add(issue.key)
    calls: list[str] = []
    sets: list[str] = []
    imports: list[str] = []
    for name in sorted(translation.keys):
        key = translation.key_index[name]
        if key in missing:
            imports.append(name)
        elif solution.status[key] is not Status.BOUND:
            continue
        elif translation.problem.is_set[key]:
            ids = sorted(model.binds[element].id for element in solution.members[key])
            sets.append(f"{name}=[{'+'.join(ids)}]")
        else:
            selected = (solution.definition[key], *solution.mutators[key])
            calls.append(f"{name}={'+'.join(sorted(model.binds[at].id for at in selected))}")
    return f"OK calls={';'.join(calls)} sets={';'.join(sorted(sets))} imports={','.join(imports)}"


def upstream_module_wide_failure(
    model: Model, translation: Translation, activation: SolverActivation
) -> bool:
    """
    Reports whether upstream refuses to plan because of a set element or a mutator anywhere in the
    module whose axis has no choice. Upstream makes that check before it knows what the roots
    reach; the solver makes it for reached keys only.
    """
    return any(
        bind.kind is not BindKind.PLAIN
        and evaluate(translation.problem.bindings[at].tags, activation)[0] is State.UNDETERMINED
        for at, bind in enumerate(model.binds)
    )
