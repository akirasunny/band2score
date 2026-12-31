# CI/CD implementation plan

Give contributors fast feedback on pull requests and give maintainers a repeatable way to build a macOS release candidate. Keep the private GarageBand library local and preserve the [README download](../README.md#launch-from-finder) until a maintainer approves a replacement.

## Phase 0 — Audit the existing suites (complete)

Run the same Python suite in a tracked-only tree, the normal checkout and an isolated tree with the historical fixture names restored. Record test IDs, required local inputs, dependency and platform assumptions, and any failures. Run the frontend checks from the lockfile. Review packaging and browser coverage separately from unit tests.

**Exit check.** Every skipped test has a known reason. Document a reproducible baseline and a way to detect unplanned skips. List missing assets and tests that require macOS or human review. See the [Phase 0 audit](ci-cd-phase-0.md).

## Phase 1 — Check pull requests and branch pushes (complete)

The [CI workflow](../.github/workflows/ci.yml) runs on pull requests targeting `dev` or `main` and pushes to those branches. Independent Ubuntu jobs use read-only repository access, no secrets, 30-minute timeouts for Python and Frontend and dependency caches keyed by the relevant manifests. A new push to a PR cancels its superseded run.

| Job | Setup | Checks |
| --- | --- | --- |
| Python | Python 3.11 and 3.13, isolated environments, `python -m pip install -e '.[gui,gui-test]'` | `python -m pip check`, then unittest discovery with the Phase 0 skip policy. Smoke-test CLI help in a separate base-only install. |
| Frontend | Node.js 24, working directory `frontend/`, `npm ci` | `npm run lint`, `npm run typecheck`, `npm test` and `npm run build` with telemetry disabled. |

Run `python scripts/ci_tests.py` in a tracked-only checkout with the test extras installed. It requires at least 84 passes and matches skipped test IDs and reasons against [the inventory](../tests/local_skips.json). When making a test independent of private fixtures, remove its entry and raise the baseline in [the runner](../scripts/ci_tests.py). In a checkout with private projects, use `python -m unittest discover -s tests -v` since fewer tests may skip.

**Exit check.** Confirm that a broken test, an unexpected skip and a TypeScript error fail their checks. Verify the counts and skip reasons in the job summaries on a real PR. Once the hosted runs are stable, require `Python 3.11`, `Python 3.13` and `Frontend` through branch protection.

## Phase 2 — Add shareable integration fixtures (complete)

[The fixture builder](../tests/synthetic_projects.py) creates a package and deterministic ZIP with one empty bar, a piano note, volume automation and a cached Drummer hit. Tests can omit the automation, Drummer or cache. The [CLI tests](../tests/test_synthetic_conversion.py) compare repeated exports and both formats, parse the score, check crop and export options, verify source bytes and retry after a truncated archive. The [API tests](../tests/test_gui.py) run the worker through browse and drop, three simultaneous overrides, unavailable percussion and a destination collision.

Seven new tests raise the clean baseline from 77 to 84 passes out of 109 discovered. The 25 private tests retain their original inputs and skip reasons. Keep private projects, reference scores, legacy scripts and generated files out of Git and hosted logs.

To compare a macOS archive with the installed CLI on synthetic inputs, run these commands from the repository root in the project environment.

```sh
scratch=$(mktemp -d)
python tests/synthetic_projects.py "$scratch/inputs"
python scripts/verify_macos.py --input-dir "$scratch/inputs"
```

The verifier defaults to the repository’s `input/` directory and fails if the selected directory is missing or contains no projects. It checks the archive signature and version, compares two worker exports per project with the CLI and checks the source hashes and symlink targets.

**Exit check.** Confirm 84 passes and 25 expected skips on both hosted Python jobs. The [full local run](ci-cd-phase-0.md#how-to-reproduce) should pass all 109 tests with historical filenames restored.

## Phase 3 — Automate browser acceptance (complete)

The `Chromium` job downloads the exact production export from the successful `Frontend` job. Only the static site is uploaded, with one-day retention. Rerun both jobs if the export has expired. The [browser suite](../tests/browser_acceptance.py) runs separately from unit discovery so CLI and GUI unit tests do not require Playwright.

Each scenario runs the Python launcher with `--no-browser` in a temporary home and working directory. Chromium blocks requests outside the local session. The suite captures the launch URL privately and records no traces or screenshots. Only the native open and save picker responses are simulated.

- Drop a synthetic ZIP and package, recover from unavailable Drummer data, check settings reset on project replacement and resolve a filename collision.
- At 360 pixels wide, use keyboard navigation, change the destination, adjust timing and dynamics, reject invalid JSON, import a staff override and preserve a pre-existing file.
- Compare each successful conversion byte for byte with the CLI. Quit must stop the launcher and its workers and clean up staged files.

Run locally from the repository root with the project environment active.

```sh
python -m pip install -e '.[gui,browser-test]'
python -m playwright install --only-shell chromium
(cd frontend && npm ci && NEXT_TELEMETRY_DISABLED=1 npm run build)
python tests/browser_acceptance.py -v
```

**Exit check.** Confirm the Chromium job passes on a real PR before making it required. Verify native dialogs separately on macOS.

## Phase 4 — Build Intel and Apple Silicon candidates (hosted verification pending)

The [macOS candidates workflow](../.github/workflows/release-macos.yml) builds both architectures in parallel. Native Apple Silicon support is part of this phase. See [GitHub’s runner list](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) for the available Intel and arm64 images.

| Target | Runner | ZIP |
| --- | --- | --- |
| Intel | `macos-15-intel` | `band2score-macOS-x86_64.zip` |
| Apple Silicon | `macos-15` | `band2score-macOS-arm64.zip` |

### Request a build

1. Merge the workflow into the default branch so [manual dispatch](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow) is available. Select a reviewed commit at the tip of `dev` or `main` that includes the workflow.
2. Wait for push CI on that commit. The [CI check](../scripts/check_macos_ci.sh) requires a successful latest run with successful Python 3.11, Python 3.13, Frontend and Chromium jobs. PR checks alone may cover a different merge commit.
3. In **Actions → macOS candidates → Run workflow**, select the branch and paste the full reviewed SHA. The workflow checks the SHA, branch tip and CI before building and again before uploading the pair. If the branch advances, review the new commit and start a fresh run.

Each runner checks the host and Python architecture, installs Python 3.13 with `.[gui,gui-test,macos-build]` and runs `npm ci` with Node 24. It removes the previous downloads from its disposable checkout, runs [build_macos.py](../scripts/build_macos.py) and [verifies](../scripts/verify_macos.py) the archive’s signature, executable architecture, version and worker output against both Phase 2 synthetic inputs. Each verified ZIP and checksum is staged for one day. Staging artifacts may exist if only one build succeeds. Only a successful pair with matching checksums produces the seven-day `macOS-candidates-<sha>-<attempt>` artifact. The workflow has read-only repository access and never publishes or replaces downloads.

### Review the exact archives

Download the paired artifact and extract the outer archive. Check the commit and version in `build.txt` against the reviewed checkout. In the extracted directory, run `shasum -a 256 -c *.zip.sha256`. Both files must pass. On each matching Mac, use native Python in the reviewed project environment and run the following from the repository root, with `CANDIDATES` set to the extracted directory.

```sh
python scripts/verify_macos.py --archive "$CANDIDATES/band2score-macOS-$(uname -m).zip"
```

**Exit check.** Verify both hosted builds and test the exact ZIPs with the full private library, Finder, Chrome and MuseScore on matching hardware. The apps are ad-hoc signed and have no Apple notarization. Keep the [Gatekeeper instructions](../README.md#launch-from-finder) visible. After manual approval, add or replace the corresponding archive, checksum and README link in a reviewed change. Retain the previous download until approval.

## Phase 5 — Optional release automation

If release frequency warrants it, publish approved, versioned ZIPs and checksums through GitHub Releases. Promote the exact tested artifact, verify the tag against `pyproject.toml` and restrict write access to the approved publishing job. Change the README download destination only after testing the new link. Retain the previous artifact for rollback.

**Exit check.** A release dry run validates version, checksum and rollback. Publishing requires explicit approval.
