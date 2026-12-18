#!/usr/bin/env python3
"""Grower sustainability dashboard: one grower, all of its fields, one HTML page.

A grower-scoped companion to ``generate_farm_kpi_dashboard.py``. It reads the
same My Farm Advisor EDA outputs the pipeline already wrote, keeps only the
fields that belong to ``--grower``, and renders the same sustainability
dashboard - the same five named sections (KPI, Exploratory Visualizations,
Geospatial Analysis, Weather Health, Soil Health) plus the closing Key findings
narrative - scoped to that one grower's fields.

Everything is shared with the all-growers generator: the loaders, KPI math, and
figures live in ``scripts/lib/farm_kpi.py`` and the page assembly in
``scripts/lib/farm_kpi_page.py``. This script only adds the grower filter and the
per-grower output layout, so the two dashboards can never drift apart.

Inputs (read from the canonical runtime tree, never downloaded here):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-eda/output/<run-name>/
  field_metrics.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/
  field_phenology_metrics.csv, seasonal_series.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/soil/ssurgo_summary.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/boundary/field_boundary.geojson

Outputs (one directory per grower, under the EDA tree):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/grower-kpi-dashboard/output/<grower>/<run-name>/
  grower_kpi_dashboard.html   the interactive dashboard page
  grower_kpi_metrics.json     the computed KPI values for the grower
  manifest.json               params, inputs, artifacts, caveats

The page inlines the Plotly.js bundle, so it is self-contained and can be served
privately. Pass --share-dir to also copy the page into a dashboard-share folder.

Usage:
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
  python generate_grower_kpi_dashboard.py --grower ia-grower --run-name assignment-3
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
    filter_frames_to_grower,
    soil_metric_table,
)
from farm_kpi_page import build_dashboard, write_outputs  # noqa: E402


PAGE_STORY = (
    "Sustainability dashboard for one grower, grouped into five named sections (KPI, "
    "Exploratory Visualizations, Geospatial Analysis, Weather Health, Soil Health) plus "
    "a closing Key findings narrative. The same panels as the all-growers sustainability "
    "dashboard, scoped to the grower's fields."
)
METRICS_STORY = (
    "Computed KPI values for the grower, the sustainability scorecard (index, four lever "
    "means, per-grower index means, and coverage), the soil-score and soil-metric scales, "
    "soil-metric coverage and per-field values, and weather-analysis context."
)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=None,
                        help="Runtime data root; defaults to $DATA_PIPELINE_DATA_ROOT")
    parser.add_argument("--grower", required=True,
                        help="Grower slug to scope the dashboard to (e.g. ia-grower)")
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
        else (DATA_ROOT / "eda" / "grower-kpi-dashboard" / "output"
              / args.grower / args.run_name)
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

    # Load every grower once, then keep only the requested grower's fields.
    all_frames = {
        "fields": _load_fields(eda_dir),
        "soil": _load_soil(),
        "pheno": None,  # filled below (phenology returns two frames)
        "series": None,
        "weather": _load_weather(),
        "boundaries": _load_boundaries(),
    }
    all_frames["pheno"], all_frames["series"] = _load_phenology(pheno_dir)

    available = sorted(str(g) for g in all_frames["fields"]["grower_slug"].dropna().unique())
    if args.grower not in available:
        raise SystemExit(
            f"grower not found: {args.grower!r}; available growers: "
            + (", ".join(available) if available else "(none)")
        )

    frames = filter_frames_to_grower(all_frames, args.grower)
    if frames["fields"].empty:
        raise SystemExit(f"grower {args.grower!r} has no fields in {eda_dir}")

    fields = frames["fields"]
    soil = frames["soil"]
    pheno = frames["pheno"]
    series = frames["series"]
    weather = frames["weather"]
    boundaries = frames["boundaries"]

    kpis = compute_kpis(fields, soil, pheno, series)
    soil_metrics = soil_metric_table(fields, soil, series)

    html = build_dashboard(
        kpis, fields, soil, pheno, series, weather, boundaries,
        soil_metrics=soil_metrics,
        title="My Farm Advisor — Grower sustainability dashboard",
        heading=f"Grower sustainability dashboard — {args.grower}",
        lede=(
            f"How sustainable is <strong>{args.grower}</strong>'s operation, what drives "
            "it, and where should they act? The Sustainability Index is a composite of "
            "four levers — rotation diversity, rotation balance, climate resilience, and "
            "soil health — and Conservation Priority flags where intervention earns the "
            "most. Each KPI carries its own data coverage."
        ),
        footer_source="generate_grower_kpi_dashboard.py",
    )

    share_dir = Path(args.share_dir).expanduser().resolve() if args.share_dir else None
    summary = write_outputs(
        out_dir=out_dir,
        html=html,
        page_file="grower_kpi_dashboard.html",
        metrics_file="grower_kpi_metrics.json",
        action="grower_kpi_dashboard",
        params={"grower": args.grower, "run_name": args.run_name},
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
