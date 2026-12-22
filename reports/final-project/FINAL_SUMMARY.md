# Final Project Summary

**Project:** Row Crop Intelligence Dashboard — integrated agricultural data
model, descriptive analytics, interactive Streamlit dashboard, and
metadata-verified Sentinel-2 correction.

**Scope:** `ia-story-grower` / `story-east-farm` (Story East Farm), Story
County, Iowa; exact **10 fields** (`ia-r1`–`ia-r10`), **2021–2025**, **50
field-years**, **3,178.5 acres / 1,286.3 ha**.

**Status:** Phase 6 implementation and final readiness validation passed. Work
remains on branch `final-project-dashboard`, uncommitted and unpushed pending
approval.

## What was delivered

- **Phase 3 integrated model** (`derived/integrated/`): field master, 50
  field-years, 18,260 daily weather rows, 863 sensor-separated NDVI
  observations (450 Sentinel-2 + 413 Landsat), 1,838 static soil rows, coverage
  table, and provenance manifest.
- **Phase 4 analytics** (`derived/analytics/`): farm/field overview, crop
  rotation, weather climate metrics and comparisons, sensor-separated NDVI
  summaries/trends, SSURGO/SoilGrids static soil views, field benchmarking, 119
  missing-data notices, and 22 descriptive insights.
- **Phase 5/6 dashboard** (`my-farm-advisor/row-crop-dashboard/app.py`): six
  read-only tabs (Farm Overview, Field Map, Weather & Climate, NDVI &
  Vegetation, Soil Intelligence, Coverage & Provenance), dynamic grower/farm/
  field/year filters, 11 map layers, map focus/click selection, strict sensor
  separation, static soil handling, and provenance/limitations.
- **Phase 6 corrected Sentinel-2 outputs** (`derived/integrated-v2/` and
  `derived/analytics-v2/`): recomputed from original raw red/NIR/SCL bands with
  metadata-verified `BOA_ADD_OFFSET = -1000 DN` applied once to baseline
  `>= 04.00` scenes (52 applied, 10 unchanged).
- **Presentation fixes:** chart title/legend/value-label spacing and padding,
  dark high-contrast map boundaries, distinct multi-year weather colors with
  selected-year outline, simpler soil/drainage titles, readable table headings,
  and minute-resolution UTC validation timestamps.
- **Reports and documentation:** comprehensive final project README, phase
  reports, NDVI audit, dashboard docs, reproducibility record, and submission
  inventory.

## Key results

| Metric | Preserved Phase 3/4 | Phase 6 corrected |
| --- | ---: | ---: |
| Sentinel-2 5-year field-year mean peak NDVI | 0.673313 | **0.875092** |
| Sentinel-2 2021 mean peak | 0.882534 | **0.882534** |
| Sentinel-2 2022–2025 mean peak | 0.621007 | **0.873231** |
| Landsat 5-year mean peak NDVI | 0.901882 | **0.901882** (unchanged, separate) |
| Sentinel-2 eligible field-years / observations | 50 / 282 | **50 / 282** |
| Sentinel-2 rows / scenes | 450 / 62 | **450 / 62** |

- **`ia-r8` 2024:** all **9** Sentinel-2 observations retained; eligible
  corrected peak **0.229933** on 2024-06-09 remains far below the other nine
  2024 fields (**0.850611–0.912910**). Low-valid and out-of-season scenes are
  retained with explicit flags; no explanation is forced, and no values are
  removed or interpolated. `ia-r8` Landsat remains explicitly missing.
- **Crop/weather:** 29 Corn / 21 Soybeans field-years; 33 of 40 transitions
  changed; 2021–2025 growing-season mean precipitation **515.7 mm**, mean
  temperature **19.7 °C**, GDD **1,851.9 °C-day** (NASA POWER grid-cell data).
- **Soil:** SSURGO weighted topsoil pH **6.72**, organic matter **4.37%**,
  clay **27.0%**, AWC **0.190 cm/cm**; SoilGrids 0–30 cm clay **32.9%**, pH
  **6.47**, SOC **19.2 hg/m3**, AWC unavailable. Sources remain separate and
  static.

## Validation and preservation

- Phase 6 integrated v2: **PASS 18/18** with reproducibility and preservation.
- Phase 6 analytics v2: **PASS 11/11** with reproducibility, correction
  consistency, and preservation.
- Phase 6 dashboard: **PASS 14/14** with versioned paths/cache, corrected
  statistics/`ia-r8`, presentation, AppTest interactions, snapshot, and
  full-baseline checks.
- Legacy dashboard regression: **PASS 11/11**.
- Unit and AppTest suite: **PASS 68/68**.
- Repository validation `./scripts/validate.sh`: **PASS**.
- **Preservation:** 10,584 baseline files unchanged (0 changed, 0 missing),
  Phase 2 baseline manifest SHA-256 unchanged
  (`67c38f49df1c535eecbfdb59463c0de2c5735c8bb457a3a8178e1da9b9f34f85`), 42
  legacy outputs and 42 Phase 6 outputs match snapshots, 0 unexpected runtime
  files, and prior assignment artifacts remain present.

## Limitations

- Weather is NASA POWER grid-cell data, not field-measured weather.
- Landsat has documented missing months for 19 field-years and no eligible
  in-season observations for `ia-r8`; missing is never zero-filled.
- `ia-r8` 2024 Sentinel-2 remains unusually low after verified correction;
  retained without a forced causal explanation.
- Static soil properties are separate from annual data; SSURGO and SoilGrids
  are never merged; SoilGrids lacks AWC.
- Legacy mode preserves known-low post-2022 Sentinel-2 magnitudes; Phase 6 mode
  uses corrected v2 outputs. Sensors are never combined.
- Descriptive only: no yield estimates, management/fertilizer recommendations,
  causal claims, agronomic risk classifications, or composite soil-health
  scores.

## Reviewer launch

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
DASHBOARD_DATA_VERSION=phase6 \
PYTHONDONTWRITEBYTECODE=1 \
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m streamlit run my-farm-advisor/row-crop-dashboard/app.py
```

Runtime data live outside Git. The portable reviewer runtime package (42
versioned files, ~7.7 MB) is available from the
[GitHub Release](https://github.com/KwakuAnim123/my-farm-advisor-skills/releases/tag/final-project-runtime-v1);
setup/launch instructions, access requirements, and full reproduction commands
are documented in [`README.md`](README.md) and [`READINESS.md`](READINESS.md).
