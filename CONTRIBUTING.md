# Contributing

Corrections are the most useful contribution: a harness that does not run an
engine the way its authors intend, a setting that is wrong, a comparison rule
that treats two equal outputs as different, or a result that does not
reproduce.

## If You Maintain an Engine

The battery was written by the developers of one of the engines it measures
(see the README, Who Wrote This). Every other engine's harness was written
from that engine's public documentation, without its maintainers. Until a
maintainer has looked, a harness is our best reading and nothing more.

`REVIEW.md` lists which harnesses have been reviewed. To review yours:

1. Read the harness for your language in `engines/` and your engine's entry
   in `docs/settings.md`.
2. Open an issue with the "Harness review" template, or a pull request with
   the change. A plain "this is right" is as useful as a correction.
3. We rerun the affected phases, update the results, and record the review
   in `REVIEW.md` with a link to the issue.

A change a maintainer asks for is made unless it breaks one of the battery's
rules (README, Rules). The one that matters most often: an option that
departs from the engine's default is used only if it does not lower the
engine's agreement on the 800 READMEs. Where a request and a rule conflict,
the issue stays open and the README says so beside the result.

## Adding an Engine

An engine needs a way to render one document to HTML in memory, a released
version to pin, and a harness that speaks the protocol at the top of any
existing harness (`convert`, `time`, and `once`). Add it to `ENGINES` and
`SETTINGS` in `tools/battery.py`, pin it in the language's lockfile, run
`python3 tools/settings_page.py`, and add a row to `REVIEW.md`. If its own
project says it is a fork or a port of an engine here, is based on one, or was
written to match one, add it to `RELATIVES` in `tools/battery.py` too: relatives
do not judge each other on the short documents. A maintainer who finds a
relation there wrong or missing can correct it like any setting.

## Changing the Tools

- Run `sh scripts/check.sh` before every push. Continuous integration runs
  the same script.
- A change to how results are computed comes with a test in `tests/`, and a
  new equal-spelling rule in `tools/normalize.py` comes with a doctest that
  shows the two spellings.
- A fix for a wrong result starts with a test that fails without the fix.
- Pin every new source: a lockfile entry, or an entry in `tools/sources.json`
  with a full commit and a SHA-256.
- Never commit fetched documents, rendered output, or anything under
  `inputs/`, `results/`, or `dl/`. The READMEs and changelogs belong to
  their projects.

## Licensing of Contributions

Unless you state otherwise, any contribution you submit for inclusion in
this repository is dual licensed as in the README (MIT or Apache-2.0),
without additional terms.
