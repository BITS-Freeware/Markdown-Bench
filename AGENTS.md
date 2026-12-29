# Working in This Repository

This guide is for anyone, human or agent, changing this repository. Read the
`README.md` first: it has the battery's rules, and `CONTRIBUTING.md` says
how changes are made.

## Priorities

Fairness, then correctness, then coverage, then convenience. Never trade one
of the README's rules for a better-looking result, for any engine.

## Rules

- Change this repository by pull request, never by a push to `main`.
- Run `sh scripts/check.sh` before every push. It runs exactly what
  continuous integration runs; keep the two identical.
- Every change to how a result is computed comes with a test in `tests/`,
  and every fix for a wrong result starts with a test that fails without it.
- Treat every engine alike. A change that touches one engine's harness or
  settings says why in the pull request, and `docs/settings.md` is
  regenerated with `python3 tools/settings_page.py`.
- Pin everything that is fetched: a lockfile entry, or an entry in
  `tools/sources.json` with a full commit and a SHA-256.
- Encrypt, sign, and agree keys only with published protocols, through the
  platform's or a widely used library's implementation, and ask the
  maintainer before adding any of it.
- Pin GitHub Actions to full commit SHAs and keep workflow permissions
  read-only.
- Use the serial comma, American spelling, and Title Case headings in
  everything written here, including code comments and commit messages.

## Public Repository

Everything here is public. Never commit secrets of any kind, email
addresses, hostnames, IP addresses, local paths outside the repository, or
anything about the machines or services used to develop it.
`python3 tests/check_manifests.py` fails on an email address anywhere in the
tree. Test data uses obviously fake values (`alice`, `example.com`). Commit
messages describe the change only.

Never commit fetched documents or rendered output: nothing under `inputs/`,
`results/`, or `dl/` belongs in the repository. The documents are their
projects' work, and the README (Publishing Results) says what may be
published.
