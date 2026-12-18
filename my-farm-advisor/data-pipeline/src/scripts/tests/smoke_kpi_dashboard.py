#!/usr/bin/env python3
"""Offline-safe smoke checks for the shared farm/grower KPI dashboard builders.

Guards the committed dashboard code without writing any runtime output:

  * the shared ``_caption()`` helper is text-only and deterministic;
  * when a runtime root with the EDA CSVs is available, the full all-growers
    page builds with all five in-chart captions and 26 figures, and rebuilds
    byte-identically.

Run it with the runtime venv, the same interpreter the generators use:

  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
    "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src/scripts/tests/smoke_kpi_dashboard.py"

The full-build check is skipped (never failed) when ``DATA_PIPELINE_DATA_ROOT``
or the required input CSVs are missing, so the script stays safe in CI.
"""

from __future__ import annotations

import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve()
SCRIPTS_DIR = SCRIPT_PATH.parents[1]
for _path in (str(SCRIPTS_DIR), str(SCRIPTS_DIR / "lib")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

# In-chart caption constants stamped by the shared helper.
CAPTION_ATTRS = (
    "CAPTION_SUST_INDEX",
    "CAPTION_WATER_HEAT",
    "CAPTION_SOIL_MAP",
    "CAPTION_SCORECARD",
    "CAPTION_WEATHER_VAR",
)
EXPECTED_FIGURES = 26


class SmokeFailure(AssertionError):
    """Raised when a smoke check fails."""


def _ensure_runtime_root() -> str:
    """Return an absolute runtime root, seeding a throwaway one when unset.

    The shared lib resolves ``DATA_PIPELINE_DATA_ROOT`` at import time, so a root
    must exist before importing it. The throwaway root only lets the offline
    checks run; the full-build check then skips because no CSVs live there.
    """
    root = os.environ.get("DATA_PIPELINE_DATA_ROOT", "")
    if root and Path(root).is_absolute():
        return root
    fallback = tempfile.mkdtemp(prefix="mfa-kpi-smoke-")
    os.environ["DATA_PIPELINE_DATA_ROOT"] = fallback
    return fallback


def _load_shared():
    import farm_kpi  # type: ignore
    import farm_kpi_page  # type: ignore

    return farm_kpi, farm_kpi_page


def check_caption_helper() -> None:
    import plotly.graph_objects as go

    farm_kpi, _ = _load_shared()
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[0.0, 1.0], y=[0.0, 1.0]))
    traces_before = len(fig.data)

    farm_kpi._caption(fig, "smoke caption", bottom=64)

    annotations = list(fig.layout.annotations or [])
    if len(annotations) != 1:
        raise SmokeFailure(
            f"caption helper added {len(annotations)} annotations, expected 1"
        )
    annotation = annotations[0]
    if annotation.text != "smoke caption":
        raise SmokeFailure("caption helper did not preserve the caption text")
    if annotation.xref != "paper" or annotation.yref != "paper":
        raise SmokeFailure("caption must be a paper-referenced annotation")
    if len(fig.data) != traces_before:
        raise SmokeFailure("caption helper changed the trace count")
    if (fig.layout.margin.b or 0) != 64:
        raise SmokeFailure("caption helper did not reserve the bottom margin")

    first = go.Figure()
    second = go.Figure()
    farm_kpi._caption(first, "smoke caption", bottom=64)
    farm_kpi._caption(second, "smoke caption", bottom=64)
    if first.to_json() != second.to_json():
        raise SmokeFailure("caption output is not deterministic")


def check_full_build() -> bool:
    farm_kpi, farm_kpi_page = _load_shared()
    data_root = Path(farm_kpi.DATA_ROOT)
    eda_dir = data_root / "eda" / "field-eda" / "output" / "assignment-2"
    pheno_dir = data_root / "eda" / "ndvi-phenology-eda" / "output" / "assignment-3"
    if not (eda_dir / "field_metrics.csv").exists() or not (
        pheno_dir / "field_phenology_metrics.csv"
    ).exists():
        return False

    fields = farm_kpi._load_fields(eda_dir)
    soil = farm_kpi._load_soil()
    pheno, series = farm_kpi._load_phenology(pheno_dir)
    weather = farm_kpi._load_weather()
    boundaries = farm_kpi._load_boundaries()
    kpis = farm_kpi.compute_kpis(fields, soil, pheno, series)
    soil_metrics = farm_kpi.soil_metric_table(fields, soil, series)

    def build() -> str:
        return farm_kpi_page.build_dashboard(
            kpis, fields, soil, pheno, series, weather, boundaries,
            soil_metrics=soil_metrics,
        )

    html = build()
    for attr in CAPTION_ATTRS:
        first_line = getattr(farm_kpi, attr).split("<br>")[0]
        if first_line not in html:
            raise SmokeFailure(f"in-chart caption missing from the page: {attr}")
    figure_count = html.count("Plotly.newPlot")
    if figure_count != EXPECTED_FIGURES:
        raise SmokeFailure(
            f"page has {figure_count} figures, expected {EXPECTED_FIGURES}"
        )
    if html != build():
        raise SmokeFailure("page build is not byte-identical across runs")
    return True


def main() -> int:
    _ensure_runtime_root()
    checks: list[tuple[str, Callable[[], object]]] = [
        ("shared caption helper is text-only and deterministic", check_caption_helper),
        ("all-growers page builds with captions and 26 figures", check_full_build),
    ]
    for label, check in checks:
        result = check()
        if result is False:
            print(f"SKIP: {label} (runtime inputs unavailable)")
        else:
            print(f"PASS: {label}")
    print("PASS: KPI dashboard smoke checks completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
