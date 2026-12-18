#!/usr/bin/env python3
"""Farm KPI dashboard: field count, acreage, NDVI, rainfall, soil, sustainability.

A single self-contained Plotly HTML dashboard that rolls the My Farm Advisor EDA
outputs up into headline KPIs and per-grower breakdowns. It reads data the
pipeline has already written and draws it; it downloads nothing and re-computes
no upstream product.

The panels are grouped under five named sections, in order - KPI, Exploratory
Visualizations, Geospatial Analysis, Weather Health, Soil Health - with the
closing Key findings narrative last. The grouping is presentational: it makes the
existing panel families explicit and does not change any figure or its inputs.

KPIs:

  * Total field count and total acreage - from the field EDA metrics.
  * Average NDVI - the mean of the per-scene NDVI values the NDVI phenology EDA
    already wrote (mean peak NDVI shown alongside).
  * Average rainfall - the seasonal (Apr-Sep) and annual precipitation means.
  * Soil health score - a documented heuristic composite of the SSURGO summary
    components (organic matter, pH, CEC, available water, erosion risk).
  * Soil health section - definitions, a five-metric scorecard (soil health,
    sustainability, crop stress, conservation priority, field variability), a
    crop-stress breakdown, and conservation/variability for the six soil fields.
  * Key findings - a closing narrative derived from the same data: patterns and
    trends, the healthiest and most at-risk fields, how conditions vary, what
    decisions they inform, and which variables matter most.
  * Sustainability indicators - rotation diversity and balance, organic matter,
    erosion and pH health, and the seasonal water-vs-heat balance.
  * Exploratory panels - soil pH distribution, NDVI by field, environmental
    correlations, and a field ranking.
  * Weather analysis - multi-year rainfall trends, climate-anomaly heatmaps,
    temperature patterns with cumulative GDD, seasonal variability, and a
    weather-to-NDVI outcome panel (2021-2025, independent of the year selector).
  * Geospatial maps - field polygons filled by soil health with texture/drainage,
    and by an environmental-stress score with NDVI variability.

Each KPI carries its own coverage label because the KPIs do not share one
population: field count, acreage, and rainfall cover all fields, while NDVI and
soil cover only the fields with downloaded data.

Inputs (read from the canonical runtime tree, never downloaded here):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-eda/output/<run-name>/
  field_metrics.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/
  field_phenology_metrics.csv, seasonal_series.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/soil/ssurgo_summary.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/boundary/field_boundary.geojson

Outputs (one run under the EDA tree):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/farm-kpi-dashboard/output/<run-name>/
  farm_kpi_dashboard.html   the interactive dashboard page
  farm_kpi_metrics.json     the computed KPI values, per grower and overall
  manifest.json             params, inputs, artifacts, caveats

The page inlines the Plotly.js bundle, so it is self-contained and can be served
privately. Pass --share-dir to also copy the page into a dashboard-share folder.

The KPI math and figure builders live in scripts/lib/farm_kpi.py; the static page
assembly (sections, cards, metrics JSON, manifest) lives in
scripts/lib/farm_kpi_page.py, so the grower-level generator
(generate_grower_kpi_dashboard.py) and the optional local Plotly Dash app
(farm_kpi_dash_app.py) reuse exactly the same logic.

Usage:
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
  python generate_farm_kpi_dashboard.py --run-name assignment-3
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# --data-root must be applied before runtime-path helpers read the environment
# at import time (paths.py resolves DATA_ROOT once, at module import).
_PRE = argparse.ArgumentParser(add_help=False)
_PRE.add_argument("--data-root", default=None)
_PRE_ARGS, _ = _PRE.parse_known_args()
if _PRE_ARGS.data_root:
    os.environ["DATA_PIPELINE_DATA_ROOT"] = str(
        Path(_PRE_ARGS.data_root).expanduser().resolve(strict=False)
    )

_SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS))
sys.path.insert(0, str(_SCRIPTS / "lib"))

from farm_kpi import (  # noqa: E402
    DATA_ROOT,
    _load_boundaries,
    _load_fields,
    _load_phenology,
    _load_soil,
    _load_weather,
    compute_kpis,
    soil_metric_table,
)
from farm_kpi_page import build_dashboard, write_outputs  # noqa: E402


PAGE_STORY = (
    "Interactive KPI dashboard grouped into five named sections (KPI, Exploratory "
    "Visualizations, Geospatial Analysis, Weather Health, Soil Health) plus a closing "
    "Key findings narrative. KPI covers field count, acreage, NDVI, rainfall, soil "
    "health, and sustainability; Exploratory covers pH distribution, NDVI by field, "
    "correlations, and ranking; Geospatial covers the soil-health/texture and "
    "NDVI-variability/environmental-stress maps; Weather Health covers rainfall "
    "trends, climate anomalies, temperature/GDD, seasonal variability, and the "
    "weather-to-NDVI outcome; Soil Health covers metric definitions, the five-metric "
    "scorecard, the crop-stress breakdown, and conservation/variability; Key findings "
    "reports the data-derived narrative."
)
METRICS_STORY = (
    "Computed KPI values, per grower and overall, with the soil-score and soil-metric "
    "scales, soil-metric coverage and per-field values, and weather-analysis context."
)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=None,
                        help="Runtime data root; defaults to $DATA_PIPELINE_DATA_ROOT")
    parser.add_argument("--run-name", default="default", help="Output subdirectory name")
    parser.add_argument("--out-dir", default=None, help="Absolute output directory override")
    parser.add_argument("--field-eda-dir", default=None,
                        help="field-eda output dir; defaults to eda/field-eda/output/assignment-2")
    parser.add_argument("--phenology-dir", default=None,
                        help="ndvi-phenology-eda output dir; defaults to .../output/assignment-3")
    parser.add_argument("--share-dir", default=None,
                        help="Optional directory to copy the HTML page into (e.g. a dashboard-share folder)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    out_dir = (
        Path(args.out_dir).expanduser().resolve()
        if args.out_dir
        else (DATA_ROOT / "eda" / "farm-kpi-dashboard" / "output" / args.run_name)
    )
    eda_dir = (
        Path(args.field_eda_dir).expanduser().resolve()
        if args.field_eda_dir
        else (DATA_ROOT / "eda" / "field-eda" / "output" / "assignment-2")
    )
    pheno_dir = (
        Path(args.phenology_dir).expanduser().resolve()
        if args.phenology_dir
        else (DATA_ROOT / "eda" / "ndvi-phenology-eda" / "output" / "assignment-3")
    )

    # Load every grower, then roll them up into one page.
    fields = _load_fields(eda_dir)
    soil = _load_soil()
    pheno, series = _load_phenology(pheno_dir)
    weather = _load_weather()
    boundaries = _load_boundaries()

    kpis = compute_kpis(fields, soil, pheno, series)
    soil_metrics = soil_metric_table(fields, soil, series)
    html = build_dashboard(kpis, fields, soil, pheno, series, weather, boundaries,
                           soil_metrics=soil_metrics)

    share_dir = Path(args.share_dir).expanduser().resolve() if args.share_dir else None
    summary = write_outputs(
        out_dir=out_dir,
        html=html,
        page_file="farm_kpi_dashboard.html",
        metrics_file="farm_kpi_metrics.json",
        action="farm_kpi_dashboard",
        params={"run_name": args.run_name},
        kpis=kpis,
        soil_metrics=soil_metrics,
        soil=soil,
        series=series,
        weather=weather,
        boundaries=boundaries,
        eda_dir=eda_dir,
        pheno_dir=pheno_dir,
        page_story=PAGE_STORY,
        metrics_story=METRICS_STORY,
        share_dir=share_dir,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
