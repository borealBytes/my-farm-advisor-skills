# Final Project Submission Inventory

Readiness date: **2026-12-22**

Branch: **`final-project-dashboard`**

Status: **Approved for final GitHub publication** (PR not merged; reviewer runtime package published as a GitHub Release asset)

## 1. Repository deliverables (proposed commit)

All repository files are text/code/JSON documentation and reports. No runtime
datasets, downloaded rasters, `data/` directories, secrets, or binaries over
1 MB are included.

### Modified tracked file (1)

| Path | Change |
| --- | --- |
| `README.md` | Appends a concise **Final Project — Row Crop Intelligence Dashboard** section with coverage, key results, links to final-project reports, launch command, and validation status. Prior assignment sections are unchanged. |

### New workflow directory: `my-farm-advisor/row-crop-dashboard/` (46 files)

| Group | Count | Contents |
| --- | ---: | --- |
| Root docs/app | 4 | `app.py`, `README.md`, `GUIDE.md`, `AGENTS.md` |
| `config/` | 4 | `story_east_phase3.json`, `story_east_phase4.json`, `story_east_phase6.json`, `sentinel2_scene_metadata.json` (62 verified scenes) |
| `docs/` | 5 | `DATA_DICTIONARY.md`, `SCHEMAS.md`, `ANALYTICS.md`, `DASHBOARD.md`, `NDVI_AUDIT.md` |
| `scripts/` | 6 | `audit_phase2_readiness.py`, `build_integrated_data.py`, `validate_integrated_data.py`, `build_analytics.py`, `validate_analytics.py`, `validate_dashboard.py` |
| `src/row_crop_dashboard/` | 24 | Configuration, dependencies, loaders, integration/validation, preservation, provenance, readiness, Phase 4 analytics/validation modules, dashboard data/chart/validation modules |
| `tests/` | 3 | `test_row_crop_dashboard.py`, `test_analytics.py`, `test_dashboard.py` — **68 tests** including Streamlit AppTest interaction checks |

### New report directory: `reports/final-project/` (21 files)

| Group | Count | Contents |
| --- | ---: | --- |
| Final project overview | 4 | `README.md`, `FINAL_SUMMARY.md`, `SUBMISSION_INVENTORY.md`, `READINESS.md` |
| `phase-3/` | 4 | `README.md`, `validation_report.md`, `validation_summary.json`, `phase2_readiness_audit.json` |
| `phase-4/` | 3 | `README.md`, `validation_report.md`, `validation_summary.json` |
| `phase-5/` | 4 | `README.md`, `validation_report.md`, `validation_summary.json`, `runtime_output_hashes.json` |
| `phase-6/` | 6 | `README.md`, `validation_report.md`, `validation_summary.json`, `runtime_output_hashes.json`, `ia_r8_2024_investigation.json`, `reproducibility.md` |

**Proposed commit totals:** **1 modified tracked file + 67 new files = 68 files**
(46 workflow files + 21 report files). All files are well under 1 MB; the
largest is about 99 KB.

## 2. Validated runtime artifacts — intentionally outside Git

Runtime root: `/home/coder/my-farm-advisor-runtime` (`DATA_PIPELINE_DATA_ROOT`).
Farm root:
`data-pipeline/growers/ia-story-grower/farms/story-east-farm/`.

| Artifact | Location | Count / size | Committed? |
| --- | --- | --- | --- |
| Phase 6 corrected integrated outputs | `derived/integrated-v2/` | 10 files / 5.7 MB | No — runtime only |
| Phase 6 corrected analytics outputs | `derived/analytics-v2/` | 32 files / 2.0 MB | No — runtime only |
| Preserved legacy Phase 3/4 integrated outputs | `derived/integrated/` | 10 files / 5.5 MB | No — runtime only |
| Preserved legacy Phase 3/4 analytics outputs | `derived/analytics/` | 32 files / 2.0 MB | No — runtime only |
| Approved new runtime files total | Legacy + Phase 6 v2 | **84 files** (42 + 42) | No |
| Phase 2 baseline manifest and preserved tree | `data-pipeline/baselines/phase2_post_extension/` | **10,584 files**, ~10.35 GB | No — runtime only |
| Full farm tree | `.../farms/story-east-farm/` | ~654 MB (includes original raw inputs and prior assignments) | No |
| Shared data tree | `data-pipeline/shared/` | ~8.4 GB | No |

Runtime integrity references:

- Phase 6 v2 output hashes: `reports/final-project/phase-6/runtime_output_hashes.json`
- Legacy output hashes: `reports/final-project/phase-5/runtime_output_hashes.json`
- Phase 2 baseline manifest SHA-256:
  `67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`

## 3. External reviewer access and reproduction

The runtime tree is the only external dependency and must be readable by the
reviewer; Git alone cannot launch the dashboard.

- **Published reviewer runtime package:** GitHub Release
  https://github.com/KwakuAnim123/my-farm-advisor-skills/releases/tag/final-project-runtime-v1
  with asset `story-east-farm-phase6-runtime-v2.tar.gz` (1,059,199 bytes;
  SHA-256 `e605a41747ba2ec9823a282c2ad290b4b163fbc1f0ab8bc5c797482e1e40a7ac`)
  and `.sha256`. Contains the **42 required versioned runtime files** (7,928,727
  bytes / ~7.7 MB) plus setup/launch `README.md`, `manifest.json`, and
  `SHA256SUMS`; verified free of credentials, sensitive information, and
  unnecessary raw data.
- **Minimum prebuilt Phase 6 dashboard bundle:** `derived/integrated-v2/` and
  `derived/analytics-v2/` under the expected farm path — **42 files, 7.7 MB**,
  verified in a temporary minimal runtime at `/tmp/opencode/reviewer-runtime`
  and from the published package download at
  `/tmp/opencode/release-download-check`.
- **Full rebuild/validation bundle:** full runtime tree including raw
  Sentinel-2/Landsat rasters and manifests, farm inputs, shared data, prior
  assignment outputs, and the Phase 2 baseline.
- **Credentials:** none required for prebuilt dashboard launch or validation.
  Public data-provider network access would be needed only to recreate original
  source inputs from scratch, which is outside this submission.
- **Launch:**

  ```bash
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
  DASHBOARD_DATA_VERSION=phase6 \
  PYTHONDONTWRITEBYTECODE=1 \
  "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
    -m streamlit run my-farm-advisor/row-crop-dashboard/app.py
  ```

Full data-source list, access requirements, and commands:
[`README.md`](README.md) and [`phase-6/reproducibility.md`](phase-6/reproducibility.md).

## 4. Final validation evidence

All checks were rerun during final readiness on 2026-12-22:

| Check | Command / report | Result |
| --- | --- | --- |
| Repository validation | `./scripts/validate.sh` | **PASS** (44 pass, 0 warn, 0 fail) |
| Unit + Streamlit AppTest suite | `python -m unittest discover -s my-farm-advisor/row-crop-dashboard/tests -p 'test_*.py' -v` | **PASS 68/68**, `OK` |
| Phase 6 dashboard | `validate_dashboard.py --config my-farm-advisor/row-crop-dashboard/config/story_east_phase6.json --hash-all-baseline` | **PASS 14/14** |
| Legacy dashboard regression | `validate_dashboard.py --hash-all-baseline --report-path /tmp/opencode/legacy_dashboard_validation.json` | **PASS 11/11** |
| Phase 6 integrated v2 (recorded validation report) | `derived/integrated-v2/validation_report.json` | **PASS 18/18** |
| Phase 6 analytics v2 (recorded validation report) | `derived/analytics-v2/validation_report.json` | **PASS 11/11** |

Preservation results: 10,584 baseline files unchanged (0 changed, 0 missing),
baseline manifest SHA-256 unchanged, 42 legacy and 42 Phase 6 outputs match
recorded snapshots, 84 approved new runtime files only, 0 unexpected runtime
files, Assignment 3 `ia-r3` artifacts preserved, no tracked prior-assignment
changes, and no `__pycache__`/`.pyc` artifacts under the new submission
directories (tests run with `PYTHONDONTWRITEBYTECODE=1`).

Interactive checks are summarized in [`READINESS.md`](READINESS.md):
field/year filters, all 11 map layers, map focus/selection, sensor switching,
SSURGO/SoilGrids property selection, corrected-output propagation, and
legacy-mode regression.

## 5. Proposed Git commit and pull request details

**Branch:** `final-project-dashboard` (based on the repository default branch
`main`).

**Proposed commit message:**

```text
Add final Row Crop Intelligence Dashboard project

- add Phase 3/4/5 workflow with metadata-verified Phase 6 Sentinel-2
  BOA_ADD_OFFSET correction and versioned runtime outputs
- add read-only Streamlit dashboard with six tabs, dynamic filters,
  11 interactive map layers, strict sensor separation, and static soil views
- add unit/AppTest coverage, validation scripts, and final project reports
  covering methodology, findings, limitations, external runtime dependencies,
  readiness, and submission inventory
```

**Proposed PR title:**

```text
Final project: Row Crop Intelligence Dashboard (Phases 3–6)
```

**Proposed PR body (summary):**

```markdown
## Summary

Delivers the final Row Crop Intelligence Dashboard for Story East Farm
(`ia-story-grower` / `story-east-farm`), Story County, Iowa: exact 10 fields
(`ia-r1`–`ia-r10`), 2021–2025, 50 field-years, 3,178.5 acres.

- Phase 3 configuration-driven integrated data model
- Phase 4 descriptive analytics and static SSURGO/SoilGrids soil intelligence
- Phase 5 read-only Streamlit dashboard with six tabs, dynamic grower/farm/
  field/year filters, 11 map layers, sensor-separated NDVI, and coverage/
  provenance
- Phase 6 opt-in metadata-verified Sentinel-2 `BOA_ADD_OFFSET` correction
  with separately versioned `derived/integrated-v2` and
  `derived/analytics-v2` runtime outputs and dashboard presentation fixes
- Final project documentation, readiness verification, and submission inventory

## Key results

- Phase 6 corrected Sentinel-2 5-year mean peak NDVI: **0.875092** (preserved
  Phase 3/4: 0.673313); 2021 unchanged at 0.882534; 2022–2025 0.873231;
  Landsat unchanged and separate at 0.901882.
- `ia-r8` 2024 retains all 9 Sentinel-2 observations; eligible corrected peak
  0.229933 remains far below other 2024 fields (0.850611–0.912910); Landsat
  remains explicitly missing.
- Descriptive only: no yield estimates, management recommendations, causal
  claims, agronomic risk classifications, or composite soil-health scores.

## Validation

- Phase 6 integrated v2: PASS 18/18
- Phase 6 analytics v2: PASS 11/11
- Phase 6 dashboard: PASS 14/14
- Legacy dashboard regression: PASS 11/11
- Unit/AppTest suite: PASS 68/68
- `./scripts/validate.sh`: PASS
- Preservation: 10,584 baseline files unchanged; 42 legacy + 42 v2 runtime
  outputs preserved; prior assignments preserved.

## Runtime data note

Generated/validated runtime datasets remain outside Git under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/` per asset policy. External
reviewers need read access to the runtime bundle (minimum 42-file, 7.7 MB
`derived/integrated-v2` + `derived/analytics-v2` for prebuilt launch; full
runtime tree for rebuild/full-baseline validation). See
`reports/final-project/README.md` and `reports/final-project/READINESS.md`.
```

## 6. Approval and publication gate

Approval was granted on 2026-12-22 for final GitHub publication of these 68
files on branch `final-project-dashboard`, pushed to the fork
`KwakuAnim123/my-farm-advisor-skills` with a pull request against upstream
`borealBytes/my-farm-advisor-skills`. The pull request must **not** be merged
without further instruction. Reviewer runtime package:
https://github.com/KwakuAnim123/my-farm-advisor-skills/releases/tag/final-project-runtime-v1
