# Upstream references

The Scala implementation of distage is the authority for planning semantics. This port was not
written from the Scala sources directly: its solver, its command-line parser and the recorded
answers that pin both come from [Gore](https://github.com/7mind/gore), the Go port, which was
written from the Scala sources and checked against the released Scala artifacts. This file pins
what this port was written from and what the conformance corpora were recorded against.

| Project | Revision | Date | Used for |
| --- | --- | --- | --- |
| [7mind/gore](https://github.com/7mind/gore) | `742f5ddd085f180423e81632705de8c88a2724f4` | 2026-12-07 | the reference of this port: the solver, planning, verification, provisioning, subcontexts, the command-line parser, the role launcher, and both corpora |
| [7mind/izumi](https://github.com/7mind/izumi), tag `v1.2.25` | `054d536d9d55e2c588ad33fb08d576b64adb3e46` | 2026-04-05 | the released artifacts that are the oracles of the corpora: `io.7mind.izumi:distage-core_2.13:1.2.25` and `io.7mind.izumi:fundamentals-platform_2.13:1.2.25` |
| 7mind/izumi, branch `develop` | `27fc6cf79369bbf5250b7c84c34304b51b33a75a` | 2026-11-23 | the sources and tests that Gore read; here consulted for weak references in sets |
| [PlayQ/dics](https://github.com/PlayQ/dics) | `1968461fbf87cfd5c0b5cf6616cbf68e3f9705fe` | 2026-11-11 | precedent for the vocabulary of the DSL, for factories whose assisted keys are those that nothing binds, and for planning against a parent locator |
| [7mind/izumi-chibi-ts](https://github.com/7mind/izumi-chibi-ts) | `394e24fa36ea7dab2dbc28319bdf35e823702652` | 2026-08-17 | precedent for the vocabulary only; its axis resolution counts tags |
| [7mind/izumi-chibi-py](https://github.com/7mind/izumi-chibi-py), version 0.1.8 | `01462a2a6d18a18aca023a064a74594f4c9f3a3a` | 2025-11-06 | the previous version: precedent for names, never for behaviour; [migration-0.2.md](migration-0.2.md) lists what changed |

The revisions of izumi, DICS and izumi-chibi-ts are those that Gore's `docs/upstream-reference.md`
pins at the commit above; that file also lists the Scala sources that were read, path by path, and
states that the solver directories of `v1.2.25` and of `develop` differ only in imports and
annotations, so that the released artifact has the semantics that were read.

## What was ported from Gore

Paths on the left are relative to the root of Gore, paths on the right to the root of this
repository.

| Gore | Here |
| --- | --- |
| `internal/solver/{problem,solve,verify}.go` | `src/izumi/distage/_solver/`, extended by optional dependencies, optional roots and weak elements |
| `internal/solver/*_test.go` | `tests/solver/` |
| `internal/conformance/{model,protocol}.go`, `corpus/replay_test.go` | `tests/conformance/` |
| `planner.go`, `plan.go`, `issue.go`, `verify.go` | `src/izumi/distage/{_planner,plan,errors,verify}.py` |
| `produce.go`, `locator.go`, `subcontext.go`, `factory.go` | `src/izumi/distage/{_provision,locator,subcontext,factory}.py` |
| `cli/*.go`, `internal/conformance/clicorpus/clicorpus.go` | `src/izumi/distage/cli/`, `tests/conformance/clicorpus/` |
| `roles/*.go`, `docs/roles.md` | `src/izumi/distage/roles/`, `tests/roles/`, `docs/roles.md` |
| `planner_test.go`, `produce_test.go`, `subcontext_test.go`, `verify_test.go`, `cli/cli_test.go` | `tests/planner/`, `tests/provision/`, `tests/cli/` |

In `tests/solver/`, `tests/conformance/`, `tests/planner/` and `tests/provision/`, a test that is
derived from a test of Gore names it in a comment (`# Go: TestProduce.`), and where Gore's test is
a transcription of an upstream test, the upstream test is named as well. The tests of the command
line (`tests/cli/`) follow Gore's `cli/cli_test.go` and name upstream's `CliParserTest` where they
transcribe it.

## The recorded corpora

Both files are copies, unchanged, of files of Gore at the commit above. A test compares the
SHA-256 of each file with the value below before it replays the file.

| File | Oracle | Holds | SHA-256 |
| --- | --- | --- | --- |
| `tests/conformance/corpus/distage-1.2.25.txt.gz` (Gore: `internal/conformance/corpus/`) | `io.7mind.izumi:distage-core_2.13:1.2.25` | 56,459 questions (a module and an activation) from 4,000 generated modules, with the answer of the Scala planner to each | `182849c157e0c94f9618216bc84dee02ca5bd6081b1715c7d132f8334deae2f6` |
| `tests/conformance/clicorpus/upstream-1.2.25.txt.gz` (Gore: `internal/conformance/clicorpus/`) | `io.7mind.izumi:fundamentals-platform_2.13:1.2.25` | 34,425 command lines with the answer of the Scala parser to each, and the help text that the Scala formatter renders for 6 schemas | `6282c2c9104988ed92373329cc49491ebcd23e33a97c7100afa63d02aa2e93b4` |

The header of each file names the artifact, the seed of the generator and the digest of the Scala
driver that recorded it. The drivers (`internal/conformance/oracle/oracle.scala` and
`internal/conformance/clicorpus/cli.scala`) and the generators live in Gore, and the files are
recorded there, with scala-cli; nothing is recorded in this repository. A new recording replaces a
file together with its digest in the test that checks it and in the README beside the file.

What the corpora cover and what they do not is described in
[activation-semantics.md](activation-semantics.md), "Conformance".

## Upstream tests transcribed

Through the tests of Gore, which name them:
`distage/distage-core/src/test/scala/izumi/distage/injector/{AxisTest,PlanVerifierTest,SubcontextTest}.scala`
and `distage/distage-core/src/test/scala/izumi/distage/fixtures/PlanVerifierCases.scala` (in
`tests/solver/`, `tests/planner/` and `tests/provision/`), and
`fundamentals/fundamentals-platform/src/test/scala/izumi/fundamentals/platform/cli/CliParserTest.scala`
(in `tests/cli/`), and
`distage/distage-framework/.jvm/src/test/scala/izumi/distage/roles/test/RoleAppTest.scala` as far
as Gore's `roles/roles_test.go` transcribes it (in `tests/roles/`). Paths are relative to the root
of izumi.

## Licences

izumi is distributed under the BSD 2-Clause licence. Gore and this repository are distributed
under the MIT licence and have the same copyright holder; the corpora are data of Gore and are
redistributed under its licence. DICS and izumi-chibi-ts were read for their vocabulary; no code
or data of theirs is included.
