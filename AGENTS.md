# platform-actions

Public, reusable GitHub Actions workflows that other repositories call through
`workflow_call`: `ci.yml`, `gate.yml`, `auto-tag.yml`, `release-image.yml` and
`dependabot-auto-merge.yml`. Add no caller to `agent-preflight.yml` or
`doc-fingerprint-guard.yml`, which are deprecated, or to `production-readiness.yml`,
which has no known callers.

- `make check` runs `make lint` (needs `actionlint` and `shellcheck`) and
  `make test`. `self-ci.yml` runs it on every PR through `ci.yml`, with dry runs of
  `auto-tag.yml` and `release-image.yml`.
- `make test` includes two drift guards. Edit each pair together:
  `.github/actions/validate-agent-risk/validate-agent-risk.py` and its inlined copy
  in `agent-preflight.yml`; `.github/actions/setup-runner/action.yml` and its inlined
  copy in `ci.yml`.
- Workflow scripts stay inline: a reusable workflow checks out the caller, not this
  repository.
- No static credentials; use OIDC for cloud identity.

## Releasing

- After a compatible workflow change merges on a green gate, cut the next annotated
  `v2.x.y` tag at the merge commit, then verify the remote tag object and its peeled commit.
  Callers pin the newest full version (`git tag --sort=-v:refname`) through their own
  PRs.
- Never bypass a check, force-push or delete `main`, or move a published tag, the legacy
  `v2` included.
- A breaking input, secret, output or job-name change needs a new major version and a
  caller migration.
