# platform-actions

Reusable GitHub Actions workflows for Mindburn Labs repositories. Use them to
run a repository’s `make check`, gate merges, tag releases, and publish images.

## The v2 contract

Setup commands run with the reusable job's short-lived `GH_TOKEN`, constrained
by the caller and callee read permissions. Use that environment variable for
authenticated GitHub reads. Do not interpolate `github.token` into the caller's
`with.setup-commands`: no job token exists in that context. Checkout still does
not persist Git credentials; a subsequent private Git fetch uses a command-local
credential helper.

### Set up a caller

1. Add a `make check` target that runs the checks appropriate to the repository,
   such as lint, type checking, tests, or a build.
2. Copy [`templates/ci.yml`](templates/ci.yml) to `.github/workflows/ci.yml`.
   Pin a compatible full-version release for each workflow. Run CI on
   `pull_request`, default-branch `push`, and `merge_group` with no path filters.
3. Require one status check, `ci / gate` (the caller job id is `ci`, the
   reusable job is `gate`), through the org ruleset.
4. Copy [`templates/dependabot.yml`](templates/dependabot.yml) to
   `.github/dependabot.yml` and keep the applicable ecosystems. Copy
   [`templates/dependabot-auto-merge.yml`](templates/dependabot-auto-merge.yml)
   into `.github/workflows/` to merge patch and minor updates after `ci / gate` passes.

```yaml
jobs:
  ci:
    permissions:
      contents: read
      actions: read
      pull-requests: read
    uses: Mindburn-Labs/platform-actions/.github/workflows/ci.yml@v2.0.4
```

Repositories that release keep the `tag` and `image` jobs of
`templates/ci.yml`: on a push to the default branch, `ci` passes, `auto-tag`
pushes the next `v<semver>` tag, and `release-image` builds that tag, all in
one run:

```yaml
jobs:
  ci:
    permissions:
      contents: read
      actions: read
      pull-requests: read
    uses: Mindburn-Labs/platform-actions/.github/workflows/ci.yml@v2.0.4
  tag:
    needs: ci
    if: github.event_name == 'push'
    permissions:
      contents: write
    uses: Mindburn-Labs/platform-actions/.github/workflows/auto-tag.yml@v2.0.4
  image:
    needs: tag
    if: needs.tag.outputs.tag != ''
    permissions:
      contents: read
      packages: write
      id-token: write
      attestations: write
    uses: Mindburn-Labs/platform-actions/.github/workflows/release-image.yml@v2.0.4
    with:
      tag: ${{ needs.tag.outputs.tag }}
```

No App token is needed: the tag is pushed with `GITHUB_TOKEN`, which starts no
other workflow, so the release is chained on the `tag` output instead. A tag
cut by hand or by an agent (`git push origin v1.2.3`) goes through a
tag-triggered caller, which can coexist with the chain:

```yaml
on:
  push:
    tags: ['v*']
permissions:
  contents: read
jobs:
  image:
    uses: Mindburn-Labs/platform-actions/.github/workflows/release-image.yml@v2.0.4
    permissions:
      contents: read
      packages: write
      id-token: write
      attestations: write
```

To keep one definition, make that file both tag-triggered and
`workflow_call`-able (input `tag`), and let the chain's `image` job call it
with `uses: ./.github/workflows/<file>.yml` and `secrets: inherit`.

### `ci.yml`

The calling `ci` job grants `contents: read`, `actions: read`, and
`pull-requests: read`. The reusable workflow keeps those read permissions
available to `make check` and its setup/extra commands for Actions evidence
and pull request provenance checks. GitHub does not let a reusable workflow
raise the caller's token permissions.

| Input / secret | Default | Meaning |
| --- | --- | --- |
| `check-runner` | `ubuntu-latest` | Runner for `make check`. All callers can select `ubuntu-latest`, `ubuntu-24.04` or `ubuntu-22.04`. The private Control Plane and Console repositories can select `mindburn-qa-build` on pushes to `main`. Private Mindburn-Labs repositories can select `mindburn-ci-arm64` or `mindburn-ci-amd64` (from `v2.4.0`; `mindburn-ci`, from `v2.3.0`, selects the arm64 one), which moves every job of the workflow to that self-hosted scale set; see below. Unsupported or unauthorized selections fail before checkout. |
| `check-timeout-minutes` | `60` | Maximum duration of the `make check` job, including setup and extra commands. Available from `v2.0.8`; callers with measured longer gates can pass a larger positive integer. Required checks and cancellation handling are unchanged. |
| `setup-commands` | `''` | Shell run after toolchain setup, before `make check` (for example `npm ci`). |
| `extra-commands` | `''` | Shell run after `make check`, in the same job. |
| `check-shards` | `1` | Number of parallel `make check` jobs, 1 to 8. Each job exports `CHECK_SHARD=<i>/<N>` to the setup commands, `make check` and the extra commands, and the repository's Makefile runs its i-th part. `gate` needs every shard. A Makefile that ignores `CHECK_SHARD` runs the whole gate N times, so nothing is dropped by default. Available from `v2.2.0`. |
| secret `MINDBURN_ORG_READ_TOKEN` | none | Reads sibling Go repositories when needed. GitOps promotion readiness also needs read access to `helm-rollout-evidence` and the named producer Actions runs/artifacts. |

#### The self-hosted scale sets: `mindburn-ci-arm64`, `mindburn-ci-amd64`

`check-runner: mindburn-ci-arm64` (or `mindburn-ci-amd64`) runs `make check`,
the dependency scan, release readiness and the gate on the organization's
Actions Runner Controller scale set of that architecture instead of hosted
runners. Available from `v2.4.0` to private Mindburn-Labs repositories on
`pull_request`, `push`, `merge_group` and `workflow_dispatch`; a public or
foreign caller is refused before checkout. `mindburn-ci`, accepted since
`v2.3.0`, is the earlier name of the arm64 scale set and still selects it. The
first step checks that the job landed on the architecture the name promises.

A job there is one unprivileged pod (Ubuntu 24.04, passwordless sudo),
fresh for every job. It has no Docker daemon: `docker`, testcontainers,
`container:` and `services:` do not work, so jobs that need them stay on hosted
runners. The image carries few build tools; the workflow installs the usual
ones (`make`, a C toolchain, `gh`, `ruby`, `zstd`, `zip`, `rsync`) before
checkout. Keep the choice in a repository variable so that a repository moves
without a code change:

```yaml
jobs:
  check:
    permissions: {contents: read, actions: read, pull-requests: read}
    uses: Mindburn-Labs/platform-actions/.github/workflows/ci.yml@v2.4.0
    with:
      check-runner: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}
  browser-lane:
    runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}
    steps:
      - uses: Mindburn-Labs/platform-actions/.github/actions/setup-runner@v2.4.0
      - ...
  ci:
    needs: [check, browser-lane]
    if: always()
    uses: Mindburn-Labs/platform-actions/.github/workflows/gate.yml@v2.4.0
    with:
      results: ${{ toJSON(needs) }}
      runner: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}
```

`setup-runner` is the same tool installation for a caller's own job: a no-op
on hosted runners and wherever the tools are already present. `gate.yml`
takes `runner` (`ubuntu-latest`, `mindburn-ci-arm64` or `mindburn-ci-amd64`) from `v2.4.0`; `v2.3.0` knows only `mindburn-ci`.

#### Lanes beside `make check`: `gate.yml`

A caller whose required gate also covers its own jobs (a database lane, browser
shards, an image build) used to put them in `needs` of the `ci` job, which
makes `make check` wait for the slowest of them. Run them beside it, and call
`gate.yml` for the required check:

```yaml
jobs:
  check:
    permissions: {contents: read, actions: read, pull-requests: read}
    uses: Mindburn-Labs/platform-actions/.github/workflows/ci.yml@v2.2.1
  database-lane:
    runs-on: ubuntu-latest
    steps: [...]
  ci:
    needs: [check, database-lane]
    if: always()
    uses: Mindburn-Labs/platform-actions/.github/workflows/gate.yml@v2.2.1
    with:
      results: ${{ toJSON(needs) }}
```

`ci / gate` stays the one required check: it passes only when a job named
`check` and every other needed job is `success`. Keep `if: always()`: without
it GitHub skips the gate when a needed job fails, and a skipped job reports no
failure; with it a failed, skipped or cancelled lane reaches the gate and fails
it. The gate sees only the results it is handed, so pin the `ci` job's `needs`,
`if` and `uses`, and the `check` job's `uses`, in the caller's own tests. The
`check` call also reports `check / gate`; do not require it. Available from
`v2.2.0`; from `v2.2.1` the gate also refuses input that is not exactly one
JSON document.

Jobs:

- `make check`: installs what the tracked files call for, with caches. Go from
  the shallowest `go.mod`; Node from `package-lock.json` or `pnpm-lock.yaml`
  (version from `.nvmrc`/`.node-version`, else LTS); Python from
  `pyproject.toml` or `requirements*.txt` (`.python-version`, else 3.12); Ruby
  from a root `Gemfile`; Rust from `Cargo.toml`; Terraform and OpenTofu from
  `*.tf`; Helm from `Chart.yaml`. Then `make check`.
- `dependency scan` (pull requests and merge groups): osv-scanner runs on the
  base and on the change, and the job fails only on a HIGH or CRITICAL
  advisory (CVSS 7.0 or more, or rated HIGH/CRITICAL by GitHub) that the
  change adds. Inherited findings are reported as a notice and left to
  Dependabot.
- `release readiness`: runs only for `gitops-platform` promotion PRs and merge
  groups. It checks out the evaluator and policy from the trusted base, reads
  the exact candidate cluster tree as data, and verifies signed source-owned
  RC-01 through RC-23 evidence. It fails when the token, evidence, producer,
  or target binding is absent. The candidate's scripts never run with the
  evidence token. Unrelated repositories skip this job.
- `gate`: needs every other job and runs with `if: always()`. `make check`
  must succeed. `dependency-scan` may skip outside PRs and merge groups;
  `release-readiness` may skip outside GitOps promotion PRs and GitOps merge
  groups. A required readiness skip, missing job, failure, or cancellation
  fails the sole `ci / gate` status.

### `auto-tag.yml`

Called after `ci` on push (see the `tag` job in `templates/ci.yml`). It takes
the newest `vMAJOR.MINOR.PATCH` tag and bumps it from the conventional commits
since then: `type!:` or `BREAKING CHANGE:` is major, `feat` minor,
`fix`/`perf`/`revert` patch, anything else releases nothing. The tag is pushed
with the calling job's `GITHUB_TOKEN`, so that job grants `contents: write`;
the release is chained on the `tag` output in the same run. Optionally, pass
the `mindburn-flux` App secrets to push as the App instead: an App push also
starts `on: push: tags` workflows, and `contents: read` is then enough.

| Input / secret | Default | Meaning |
| --- | --- | --- |
| `dry-run` | `false` | Compute and print the tag; mint no token, push nothing. |
| `initial-version` | `0.1.0` | First tag when the repository has no release tag. |
| secrets `MINDBURN_FLUX_APP_ID`, `MINDBURN_FLUX_PRIVATE_KEY` | none | Optional: push as the `mindburn-flux` App. |
| output `tag` | | The tag pushed, or empty. |

### `release-image.yml`

On a `v<semver>` tag (pushed, or passed as `tag` by the chain) whose commit is
on the default branch: `setup-commands` stages anything the build needs beyond
the checkout, buildx builds every platform and pushes the index to GHCR by digest; syft writes an SPDX SBOM per
platform, attached with `cosign attest`; `cosign sign --recursive` signs keyless
through GitHub OIDC; `actions/attest-build-provenance` adds SLSA provenance;
then the signature is verified and the tag is created on that digest.
`verify-commands` runs against the pushed digest before the SBOM, signature
and tag, so a failed smoke test leaves no tag behind. A tag
that already exists in GHCR is never overwritten. Signature verification
accepts the exact reusable-workflow identity at `refs/tags/v2` or an immutable
`refs/tags/v2.x.y` tag, with the caller repository bound separately.

| Input | Default | Meaning |
| --- | --- | --- |
| `image` | `ghcr.io/<owner>/<repo>` (lowercase) | Image name without tag. |
| `context` | `.` | Build context. |
| `dockerfile` | `<context>/Dockerfile` | Dockerfile path. |
| `platforms` | `linux/amd64,linux/arm64` | Target platforms. |
| `build-args` | `''` | Newline-separated `KEY=VALUE`; a bare `KEY` takes its value from the environment (for example from `setup-commands` via `$GITHUB_ENV`). |
| `build-contexts` | `''` | Newline-separated `name=path` named contexts, relative to the workspace. |
| `tag` | the pushed git tag | Release tag. |
| `dry-run` | `false` | Build every platform; no push, signature or tag. `setup-commands` still runs; `verify-commands` does not. |
| `setup-commands` | `''` | Shell run at the workspace root after checkout, before the build: clone sibling repositories, stage contexts inside the workspace. Env: `MINDBURN_ORG_READ_TOKEN`, `RELEASE_IMAGE`, `RELEASE_TAG`, `SOURCE_SHA`. |
| `verify-commands` | `''` | Shell run after the push by digest, before SBOM, signature and tag (for example a runtime smoke test). Env: `RELEASE_IMAGE`, `RELEASE_TAG`, `RELEASE_DIGEST`, `SOURCE_SHA`, `RELEASE_PLATFORMS_FILE` (`os/arch<TAB>digest` lines). |
| secret `MINDBURN_ORG_READ_TOKEN` | none | Read token for sibling repositories, exposed to `setup-commands` only. |
| outputs `image`, `tag`, `digest` | | What was published. |

### `dependabot-auto-merge.yml`

Called from `pull_request` (see
[`templates/dependabot-auto-merge.yml`](templates/dependabot-auto-merge.yml)).
For a Dependabot PR whose update type is patch or minor, it arms GitHub
auto-merge (`gh pr merge --auto --squash`), so the PR merges when the required
checks pass and stays open when they fail. Majors are left for review. It arms
nothing while the base branch has no required-status-check rule, because
auto-merge would then merge without CI. The repository needs "Allow
auto-merge".

| Input / secret | Default | Meaning |
| --- | --- | --- |
| `update-types` | `version-update:semver-patch,version-update:semver-minor` | Update types that merge automatically. |
| secrets `MINDBURN_FLUX_APP_ID`, `MINDBURN_FLUX_PRIVATE_KEY` | none | Optional, stored as Dependabot secrets: arm auto-merge as the App, so the merge push runs CI on the default branch (and auto-tag). A `GITHUB_TOKEN` merge starts no push workflow. |

### Deprecated

`agent-preflight.yml` and `doc-fingerprint-guard.yml` are deprecated in favour
of `ci.yml@v2.0.4`. They keep working for repositories that still call them
until those callers migrate. `production-readiness.yml` has no known callers.

Before migrating from `agent-preflight.yml`, review local Go module replacements.
The legacy workflow scans up to three directory levels and treats the first path
segment after `../` in a line-form replacement as a sibling repository. `ci.yml`
reads tracked `go.mod` files and resolves each replacement from its module's
directory. A nested module can therefore use `../local-dep` inside the checkout
with `ci.yml`. Keep `MINDBURN_ORG_READ_TOKEN` in the caller's secrets if an
external sibling is required and vendored dependencies do not satisfy the build.

See the [release runbook](docs/runbook.md) to publish a workflow version or
recover a caller.

## Local commands

```bash
make check   # lint + test
make lint    # actionlint (with shellcheck on every run: block) and shellcheck on *.sh
make test    # Python unit tests in tests/
```

The workflow scripts are inline, because a reusable workflow checks out the
caller and cannot read files from this repository. `tests/` runs those inline
scripts against fixtures. On a pull request, `self-ci.yml` runs `ci.yml`, a dry
run of `auto-tag.yml`, a dry-run multi-arch build of `release-image.yml` with
`setup-commands` and a named build context, and, on this repository's own
Dependabot PRs, `dependabot-auto-merge.yml`.

## Ownership and security

- `agent.yaml` lists `architecture-platform` as the owner. GitHub requests
  advisory review from `@Mindburn-Labs/admins`.
- **Dependencies:** Dependabot (`.github/dependabot.yml`) keeps the pinned action SHAs current.
- **Security disclosures:** see [SECURITY.md](SECURITY.md) — report privately to `security@mindburn.org`.
