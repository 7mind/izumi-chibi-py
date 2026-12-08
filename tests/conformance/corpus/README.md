# Recorded answers of the Scala distage

`distage-1.2.25.txt.gz` holds 56,459 questions and the answers of the planner of
`io.7mind.izumi:distage-core_2.13:1.2.25`: 4,000 random modules with up to 10 keys and 4 axes of 2
or 3 choices, each planned under every partial activation of its axes (39,184 of the questions use
a partial activation). The modules contain definitions, set elements and mutators, and no cycles.
The first lines of the file name the artifact, the seed of the generator and the digest of the
driver that recorded it.

`tests/conformance/test_replay.py` replays the file against the solver, without a JVM:

| | Cases |
| --- | --- |
| same verdict, same definition per key, same mutators, same set members, same unbound keys | 52,885 |
| upstream refuses the module because a set element or a mutator anywhere in it is tagged on an axis without a choice; the solver looks only at the keys that the roots reach, and plans | 3,574 |
| any other difference | 0 |

## Origin

The file is a copy, unchanged, of `internal/conformance/corpus/distage-1.2.25.txt.gz` of Gore, the
Go port of distage, at its commit `742f5dd`. Gore recorded it with the Scala driver
`internal/conformance/oracle/oracle.scala`; its `docs/activation-semantics.md` describes what the
comparison covers and what it does not.

    sha256  182849c157e0c94f9618216bc84dee02ca5bd6081b1715c7d132f8334deae2f6

## Licence

Gore is a sibling of this project, of the same copyright holder, and is distributed under the MIT
licence, as this project is.
