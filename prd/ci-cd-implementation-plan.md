# CI/CD implementation plan

Give contributors fast feedback on pull requests and give maintainers a repeatable way to build a macOS release candidate. Keep the private GarageBand library local and preserve the [README download](../README.md#launch-from-finder) until a maintainer approves a replacement.

## Phase 0 — Audit the existing suites (complete)

Run the same Python suite in a tracked-only tree, the normal checkout and an isolated tree with the historical fixture names restored. Record test IDs, required local inputs, dependency and platform assumptions, and any failures. Run the frontend checks from the lockfile. Review packaging and browser coverage separately from unit tests.

**Exit check.** Every skipped test has a known reason. Document a reproducible baseline and a way to detect unplanned skips. List missing assets and tests that require macOS or human review. See the [Phase 0 audit](ci-cd-phase-0.md).

## Phase 1 — Check pull requests and branch pushes (hosted verification pending)

The [CI workflow](../.github/workflows/ci.yml) runs on pull requests targeting `dev` or `main` and pushes to those branches. Independent Ubuntu jobs use read-only repository access, no secrets, 15-minute timeouts and dependency caches keyed by the relevant manifests. A new push to a PR cancels its superseded run.

| Job | Setup | Checks |
| --- | --- | --- |
| Python | Python 3.11 and 3.13, isolated environments, `python -m pip install -e '.[gui,gui-test]'` | `python -m pip check`, then unittest discovery with the Phase 0 skip policy. Smoke-test CLI help in a separate base-only install. |
| Frontend | Node.js 24, working directory `frontend/`, `npm ci` | `npm run lint`, `npm run typecheck`, `npm test` and `npm run build` with telemetry disabled. |

Run `python scripts/ci_tests.py` in a tracked-only checkout with the test extras installed. It requires at least 77 passes and matches skipped test IDs and reasons against [the inventory](../tests/local_skips.json). When making a test independent of private fixtures, remove its entry and raise the baseline in [the runner](../scripts/ci_tests.py). In a checkout with private projects, use `python -m unittest discover -s tests -v` since fewer tests may skip.

**Exit check.** Confirm that a broken test, an unexpected skip and a TypeScript error fail their checks. Verify the counts and skip reasons in the job summaries on a real PR. Once the hosted runs are stable, require `Python 3.11`, `Python 3.13` and `Frontend` through branch protection.

## Phase 2 — Add shareable integration fixtures

Generate small, deterministic projects from synthetic records. Start with the existing one-note project in [test_dynamics_export.py](../tests/test_dynamics_export.py) and the decoder sample in [test_inspect.py](../tests/test_inspect.py). Share builders for package and ZIP parity, percussion, volume automation, unavailable caches and malformed input. Keep original projects, reference scores and legacy scripts out of Git and CI logs. The current `fixtures/` ignore rule matches nested directories too. Use tracked builder code and temporary outputs.

Test actual CLI and API conversions, valid MusicXML, stable repeat exports, crop and override behavior, diagnostics, failure recovery and source preservation. Retain the private regression suite for musical fidelity. Review each change to the list of expected skips.

**Exit check.** The hosted suite exercises these paths from a fresh checkout without local data. The full private regression suite still passes. Give [verify_macos.py](../scripts/verify_macos.py) an explicit synthetic input directory option, preserving its current local default and failure on empty input.

## Phase 3 — Automate browser acceptance

Add a Playwright Chromium job after the build. Serve the production static export through the Python launcher with `--no-browser`, a temporary home and a writable working directory. Keep the private session URL out of logs and artifacts. Use generated inputs and simulate only OS-specific picker responses on Linux. Exercise drop, destination conflicts, settings, JSON imports, invalid edits, retry, keyboard navigation, narrow layout, offline conversion and Quit cleanup. Compare downloaded or written scores with direct CLI results.

**Exit check.** The job fails on mismatched exports and leaked child processes. Keep screenshots and traces limited to sanitized synthetic runs. Verify real native dialogs separately on macOS.

## Phase 4 — Build a macOS candidate on demand

Add a separate manually dispatched `.github/workflows/release-macos.yml` for a reviewed commit. Require successful checks for that same commit. Select a supported Intel runner explicitly and assert `platform.machine() == "x86_64"` before building. Recheck [GitHub's runner list](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) when implementing. Use Python 3.13 and Node 24, install `.[gui,gui-test,macos-build]` and run `npm ci` in `frontend/`.

Run [build_macos.py](../scripts/build_macos.py) in a fresh workspace after removing the pre-existing tracked ZIP from the disposable runner. Verify the new archive using Phase 2 inputs, check the signature and version, and produce a SHA-256 checksum. Upload only the verified ZIP, checksum and commit/version information as a temporary workflow artifact. Keep publication manual.

**Exit check.** A failed or stale build produces no candidate. Download the candidate, verify its checksum and test that exact archive locally with the full input library, Finder, Chrome and MuseScore. After approval, replace the [tracked Intel archive](../dist/macos/band2score-macOS-x86_64.zip) through a reviewed change. Keep the current ad-hoc signing limitations visible.

## Phase 5 — Optional release automation

If release frequency warrants it, publish approved, versioned ZIPs and checksums through GitHub Releases. Promote the exact tested artifact, verify the tag against `pyproject.toml` and restrict write access to the approved publishing job. Change the README download destination only after testing the new link. Retain the previous artifact for rollback.

**Exit check.** A release dry run validates version, checksum and rollback. Publishing requires explicit approval.

## Phase 6 — Optional native Apple Silicon support

Build a separate arm64 candidate on a native runner. Apply the same packaged tests and manual Finder, browser and MuseScore checks on Apple Silicon. Keep Intel verification independent.

**Exit check.** Both architectures have verified, separately named downloads with matching documentation and checksums.
