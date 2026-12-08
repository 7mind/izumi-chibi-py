# Recorded answers of the upstream command-line parser

`upstream-1.2.25.txt.gz` holds the answers of the released Scala parser and help formatter of
`io.7mind.izumi:fundamentals-platform_2.13:1.2.25` (`izumi.fundamentals.platform.cli`) to
generated questions:

- 34,425 command lines (every sequence of up to three tokens from a fixed list, then 20,000 random
  longer ones), each with the parse result (or the duplicated roles) in a canonical text form;
- the help of six schemas (`launcher`, `empty`, `global-doc`, `roles-only`, `whitespace`,
  `options-no-doc`), as bytes in hex.

`izumi.distage.cli` must give the recorded answer to every line, and its help must equal the
recorded text byte for byte. `clicorpus_support.py` reads the file and renders answers in the canonical form;
`test_clicorpus.py` replays them.

The file was recorded by the sibling project Gore (<https://github.com/7mind/gore>, commit
`742f5dd`, MIT licence, the same copyright holder) and is copied here unchanged. Its header names
the oracle, the generator seed and the digest of the Scala driver.

SHA-256 of the file: `6282c2c9104988ed92373329cc49491ebcd23e33a97c7100afa63d02aa2e93b4`
(`test_clicorpus.py` asserts it).

The file is recorded again in Gore, which holds the generator and the Scala driver; it is not
recorded here. A new recording replaces the file together with the digest in `clicorpus_support.py` and in
this README.
