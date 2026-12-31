# Phase 0 — Test and fixture audit

**Ready for [Phase 1](ci-cd-implementation-plan.md).** A fresh checkout can run 77 Python tests and all four frontend tests with no private assets. The remaining 25 Python cases passed locally. No additional fixtures are required to run the current suite.

## Reproduced baseline

Audited commit `6d2e22e` on 2026-12-30 on Intel macOS, Python 3.13.13, Node.js 24.14.1 and npm 11.11.0. The clean source came from `git archive HEAD`. The Python environment was a new virtual environment installed from that snapshot with `.[gui,gui-test]`. All four runs discovered the same 102 test IDs across 18 modules. No tests failed.

| Python environment and data | Passed | Skipped | Interpretation |
| --- | ---: | ---: | --- |
| Tracked files only, GUI and test dependencies installed | 77 | 25 | Expected Phase 1 baseline |
| Tracked files only, site packages disabled with `-S` | 67 | 35 | Negative control. Missing optional dependencies silently skip ten more GUI tests. |
| Working checkout with local input and reference files | 83 | 19 | Six more cases run with the current filenames. |
| Isolated tree with current and historical project names | 102 | 0 | All private regressions exercised |

The clean installation passed `python -m pip check` and `band2score convert --help`. In a fresh `frontend/` directory, `npm ci`, lint, type checking, four Node tests and the static build passed in that order. The tests cover JSON validation and preservation. Browser interactions are outside these four tests.

Python 3.11 and Ubuntu remain to be tested in Phase 1. The fresh install reported a Starlette TestClient deprecation warning for httpx and npm warned that ESLint 9 is deprecated. Neither broke this run. Keep those upgrades separate from establishing the baseline.

## Expected skips

[tests/local_skips.json](../tests/local_skips.json) records the 25 exact unittest IDs and reasons from the clean run. It is an audit record for Phase 1. It does not disable any test. Each case is counted once below, even when it needs multiple assets.

| Cases | Required local assets | Coverage |
| ---: | --- | --- |
| 6 | Historical M01 Drummer package alone | Arranged dynamics, track clocks, two dynamics exports, MusicXML round trip, volume crop |
| 5 | Historical M01 Drummer package and `無可奈何 v3_drums.musicxml` | Tempo, notation, cached attacks, percussion append and rhythm |
| 3 | Historical M01 Drummer package and JSON evidence | Automation uses `M01_automation_raw.json`. Raw inspection also needs `wukenahe_parser.json`. Interpreted dynamics uses `M01_dynamics_experiment.json`. |
| 1 | Historical M01 Drummer package and `phase_0_scripts/band_score_v02.py` with legacy imports | Timeline parity with the experimental parser |
| 1 | Historical M01 pitched package | Conversion without Drummer |
| 1 | Historical M11.5 package | Repeated and trimmed automation |
| 2 | Historical M12 package | Measure-based keys use the tracked example. Metadata parity also needs `名二子說 v5.musicxml`. |
| 1 | `fixtures/名二子說 v5.musicxml` alone | Reference rest placement |
| 1 | `input/M09*/Alternatives/000/ProjectData` | Loop windows and partial cycles |
| 2 | `input/M01_TBD.band` | Configured retry and a deliberately removed Drummer cache |
| 2 | `input/M01_ANOR.band` | Late collision and Finder reveal command. Browse/drop parity also needs `M01_ANOR.band.zip`. |

The final four rows account for the six cases available in the ordinary checkout. The first seven rows use historical names. See the [verified name mapping](gui-implementation-plan.md#phase-4-local-acceptance). No private scores, reference dumps or legacy code are needed on hosted runners.

## How to reproduce

Run from the repository root in a shell with Python 3.11+ and Node.js 24. The commands create an isolated directory. Keep the private-data step on the maintainer's Mac.

```sh
scratch=$(mktemp -d)
mkdir "$scratch/clean"
git archive HEAD | tar -xf - -C "$scratch/clean"
python3 -m venv "$scratch/venv"
py="$scratch/venv/bin/python"
(
  cd "$scratch/clean" &&
  "$py" -m pip install -e '.[gui,gui-test]' &&
  "$py" -m pip check &&
  "$py" -m unittest discover -s tests -v
)
(
  cd "$scratch/clean/frontend" &&
  npm ci && npm run lint && npm run typecheck && npm test &&
  NEXT_TELEMETRY_DISABLED=1 npm run build
)
```

To repeat the full local run, continue in the same shell. The links point into the original checkout. Do not publish the temporary tree, its logs or generated reports.

```sh
mkdir -p "$scratch/full/input"
git archive HEAD tests examples src | tar -xf - -C "$scratch/full"
for project in input/*.band*; do
  ln -s "$PWD/$project" "$scratch/full/$project"
done
ln -s "$PWD/fixtures" "$scratch/full/fixtures"
ln -s "$PWD/phase_0_scripts" "$scratch/full/phase_0_scripts"
ln -s "$PWD/input/M01_TBD.band" "$scratch/full/input/M01 無可奈何_score.band"
ln -s "$PWD/input/M01_ANOR.band" "$scratch/full/input/M01 不繫舟_score.band"
ln -s "$PWD/input/M11.5_TBD.band" "$scratch/full/input/M11.5 三夢記_score.band"
ln -s "$PWD/input/M12_ANOR.band" "$scratch/full/input/M12 名二子說_score.band"
(cd "$scratch/full" && "$py" -m unittest discover -s tests -v)
```

## Phase 1 checks and later work

- Use unittest discovery with `tests` as the start directory so IDs match the inventory. Compare the actual `test.id()` and reason pairs from `TestResult.skipped` with the inventory. Fail on errors, failures, unexpected skips, changed reasons or stale entries. Require at least the baseline number of passing cases. Review changes to the baseline alongside tests. A total count alone would miss one skip replacing another.
- Always install both Python extras for the main job. The `gui-test` extra supplies httpx but does not install the GUI itself. Check the base-only CLI separately. Keep the tracked `examples/m12-key-signatures.json` in any sparse checkout.
- Reuse the binary sample in [test_inspect.py](../tests/test_inspect.py), the playable one-note project in [test_dynamics_export.py](../tests/test_dynamics_export.py) and synthetic records in [test_cli_config.py](../tests/test_cli_config.py). The four fixture-dependent GUI tests are strong candidates for Phase 2. The unanchored `fixtures/` rule in [.gitignore](../.gitignore) also matches `tests/fixtures/`.
- The previous Playwright checks ran from temporary scripts. Commit browser tests in Phase 3. Keep native Finder interaction and MuseScore readability as manual acceptance checks.
- [build_macos.py](../scripts/build_macos.py) uses macOS tools. [verify_macos.py](../scripts/verify_macos.py) currently requires the ignored `input/` directory. Do not use the tracked release ZIP as evidence that a CI build succeeded. Require a newly built candidate and synthetic verification inputs before automating delivery.
