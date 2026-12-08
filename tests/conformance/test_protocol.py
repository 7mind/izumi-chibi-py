"""The reader of the corpus."""

import random

import pytest

from tests.conformance.model import Activation, GenOptions, Model, activation_text, generate
from tests.conformance.protocol import UPSTREAM_REFUSES, parse_corpus, protocol

PLANNED = "OK calls= sets= imports="


# Go: TestProtocolRoundTrip.
def test_what_protocol_writes_parse_corpus_reads_back() -> None:
    rng = random.Random(3)
    models: list[Model] = []
    activations: list[list[Activation]] = []
    questions: list[str] = []
    answers: list[str] = []
    for at in range(200):
        model = generate(
            rng, f"m{at}", GenOptions(sets=True, mutators=True, max_keys=8, max_axes=4)
        )
        asked = model.activations(partial=True)
        models.append(model)
        activations.append(asked)
        questions.append(protocol(model, asked))
        for act in range(len(asked)):
            answer = "ERR ConflictResolutionFailed" if act % 2 == 0 else PLANNED
            answers.append(f"PLAN {model.id} a{act} {answer}\n")
    text = "# a header\n== INPUT\n" + "".join(questions) + "== OUTPUT\n" + "".join(answers)

    corpus = parse_corpus(text.splitlines())

    assert corpus.header == ["a header"]
    # an axis is known to the reader only through the tags that mention it, which is all that a
    # generated model declares
    assert corpus.models == models
    expected = [
        (
            model.id,
            f"a{act}",
            activation_text(activation),
            UPSTREAM_REFUSES if act % 2 == 0 else PLANNED,
        )
        for model, asked in zip(models, activations, strict=True)
        for act, activation in enumerate(asked)
    ]
    assert [
        (case.model.id, case.act_id, activation_text(case.activation), case.upstream)
        for case in corpus.cases
    ] == expected
    assert all(case.model is corpus.models[int(case.model.id[1:])] for case in corpus.cases)


# Go: TestParseCorpusRejectsWhatItCannotRepresent.
@pytest.mark.parametrize(
    "text",
    [
        pytest.param("== INPUT\nMODEL m\nROOTS k\nACT a0 -\nEND\n== OUTPUT\n", id="answer missing"),
        pytest.param(
            "== INPUT\nMODEL m\nSET s\nSETEL e1 other s - -\nEND\n== OUTPUT\n",
            id="shared implementation",
        ),
        pytest.param("MODEL m\n", id="line outside a section"),
        pytest.param("== INPUT\nBIND b k - -\n", id="binding outside a model"),
        pytest.param(
            "== INPUT\nMODEL m\nROOTS k\nACT a0 -\nEND\n== OUTPUT\nPLAN m a0 THROW RuntimeException\n",
            id="driver threw",
        ),
        pytest.param(
            "== INPUT\nMODEL m\nBIND b k novalue -\nEND\n== OUTPUT\n", id="malformed point"
        ),
    ],
)
def test_parse_corpus_rejects_what_it_cannot_represent(text: str) -> None:
    with pytest.raises(ValueError):
        parse_corpus(text.splitlines())
