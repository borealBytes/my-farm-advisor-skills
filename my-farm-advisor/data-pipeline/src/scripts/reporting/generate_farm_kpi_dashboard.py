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

The KPI math and figure builders live in scripts/lib/farm_kpi.py so the optional
local Plotly Dash app (farm_kpi_dash_app.py) can reuse exactly the same logic.

Usage:
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
  python generate_farm_kpi_dashboard.py --run-name assignment-3
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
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

import plotly.graph_objects as go  # noqa: E402

_SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS))
sys.path.insert(0, str(_SCRIPTS / "lib"))

from farm_kpi import (  # noqa: E402
    AWC_CV_REF,
    AWC_REF_IN,
    CAVEATS,
    CEC_REF,
    CLAY_CV_REF,
    DATA_ROOT,
    EROSION_SCORE,
    GDD_BASE_C,
    OM_REF_PCT,
    PH_IDEAL,
    PH_PENALTY_PER_UNIT,
    PH_SD_REF,
    SHANNON_MAX,
    STRESS_SCALES,
    WEATHER_SEASON_MONTHS,
    _fig_acreage,
    _fig_div,
    _fig_env_correlation,
    _fig_field_ranking,
    _fig_fields_acreage,
    _fig_map,
    _fig_ndvi,
    _fig_ndvi_by_field,
    _fig_rainfall,
    _fig_soil_conservation_variability,
    _fig_soil_health_by_field,
    _fig_soil_map,
    _fig_soil_metric_definitions,
    _fig_soil_ph_distribution,
    _fig_soil_radar,
    _fig_soil_scorecard,
    _fig_soil_stress_breakdown,
    _fig_stress_map,
    _fig_sustainability_rotation,
    _fig_sustainability_soil,
    _fig_water_heat,
    _fig_weather_anomalies,
    _fig_weather_outcome,
    _fig_weather_rainfall,
    _fig_weather_temp_gdd,
    _fig_weather_variability,
    _fmt,
    _json_records,
    _load_boundaries,
    _load_fields,
    _load_phenology,
    _load_soil,
    _load_weather,
    _plotly_bundle,
    _rel,
    _sha256,
    compute_kpis,
    key_findings,
    soil_metric_coverage,
    soil_metric_means,
    soil_metric_table,
    weather_monthly_climatology,
    weather_outcome_table,
    weather_seasonal_table,
)


# --------------------------------------------------------------------------- #
# page
# --------------------------------------------------------------------------- #


def _kpi_cards(kpis: dict) -> str:
    o = kpis["overall"]
    cards = [
        ("Total field count", _fmt(o["fields"]), f"{o['growers']} growers · boundaries + weather"),
        ("Total acreage", f"{_fmt(o['acres'])} ac", f"{_fmt(o['hectares'])} ha · all fields"),
        ("Average NDVI", _fmt(o["ndvi_scene_mean"], 3),
         f"mean of scenes · {o['ndvi_field_years']} field-years / {o['ndvi_fields']} fields"),
        ("Average rainfall", f"{_fmt(o['rainfall_seasonal_mm'])} mm",
         f"Apr–Sep seasonal · {_fmt(o['rainfall_annual_mm'])} mm annual · all fields"),
        ("Soil health score", _fmt(o["soil_health_mean"], 1),
         f"heuristic composite (/100) · {o['soil_fields']} fields with soil"),
        ("Sustainability", _fmt(o["rotation_shannon_mean"], 2),
         "mean rotation diversity (Shannon) · see indicators"),
    ]
    items = "\n".join(
        f'<div class="kpi"><span class="kpi-label">{label}</span>'
        f'<span class="kpi-value">{value}</span>'
        f'<span class="kpi-meta">{meta}</span></div>'
        for label, value, meta in cards
    )
    return f'<section class="kpis">{items}</section>'


def _panel(title: str, note: str, fig: go.Figure, div_id: str,
           wide: bool = False) -> str:
    css = "panel wide" if wide else "panel"
    return (
        f'<section class="{css}"><h2>{title}</h2>'
        f'<p class="note">{note}</p>{_fig_div(fig, div_id)}</section>'
    )


def _findings_block(sections: list[dict]) -> str:
    """Wide panel rendering the data-derived Key findings narrative."""
    if not sections:
        return ""
    parts = []
    for section in sections:
        items = "".join(f"<li>{bullet}</li>" for bullet in section["bullets"])
        parts.append(f"<h3>{section['title']}</h3><ul>{items}</ul>")
    return (
        '<section class="panel wide">'
        '<p class="note">What the panels above show: the patterns and trends, the '
        'healthiest and most at-risk fields, how conditions vary, what decisions they '
        'inform, and which variables matter most. Derived from the same data as the '
        'panels; read the soil and correlation statements as exploratory.</p>'
        + "".join(parts) + '</section>'
    )


def _page(kpis: dict, sections: list[dict], footer: str) -> str:
    rendered = []
    for section in sections:
        parts = [
            '<section class="section">',
            f'<h2 class="section-title">{section["title"]}</h2>',
        ]
        if section.get("cards"):
            parts.append(_kpi_cards(kpis))
        parts.append(f'<div class="grid">{"".join(section["panels"])}</div>')
        parts.append('</section>')
        rendered.append("".join(parts))
    body = "\n  ".join(rendered)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>My Farm Advisor — Farm KPI dashboard</title>
<style>
  :root {{ --bg:#0f1410; --panel:#161d17; --line:#26332a; --text:#e8efe9; --muted:#9db3a3; --accent:#7bc96f; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:36px 20px 64px; background:radial-gradient(1200px 600px at 20% -10%, #1c2a1e 0%, var(--bg) 55%);
    color:var(--text); font:15px/1.55 ui-sans-serif,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }}
  .wrap {{ max-width:1180px; margin:0 auto; }}
  header {{ margin-bottom:22px; }}
  .kicker {{ display:inline-block; font-size:12px; letter-spacing:.14em; text-transform:uppercase; color:var(--accent);
    border:1px solid var(--line); border-radius:999px; padding:5px 12px; margin-bottom:14px; }}
  h1 {{ font-size:28px; margin:0 0 8px; letter-spacing:-.02em; }}
  p.lede {{ color:var(--muted); margin:0; max-width:82ch; }}
  .section {{ margin:30px 0 0; }}
  .section-title {{ font-size:19px; margin:0 0 12px; letter-spacing:-.01em;
    border-bottom:1px solid var(--line); padding-bottom:8px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; margin:0 0 14px; }}
  .kpi {{ background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:14px 16px; }}
  .kpi-label {{ display:block; font-size:12px; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); }}
  .kpi-value {{ display:block; font-size:30px; font-weight:700; margin:6px 0 2px; letter-spacing:-.02em; }}
  .kpi-meta {{ display:block; font-size:12px; color:var(--muted); }}
  .grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; }}
  .panel {{ background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:16px 18px; margin:0; }}
  .panel.wide {{ grid-column:1 / -1; }}
  .panel h2 {{ font-size:15px; margin:0 0 4px; }}
  .panel h3 {{ font-size:13px; margin:14px 0 4px; color:var(--accent); letter-spacing:.02em; }}
  .panel ul {{ margin:0; padding-left:18px; }}
  .panel li {{ margin:3px 0; font-size:13px; }}
  .panel .note {{ color:var(--muted); font-size:13px; margin:0 0 10px; }}
  footer {{ margin-top:34px; padding-top:16px; border-top:1px solid var(--line); color:var(--muted); font-size:13px; }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; }}
  @media (max-width:820px) {{ .kpis,.grid {{ grid-template-columns:1fr; }} }}
</style>
<script>{_plotly_bundle()}</script>
</head>
<body>
<div class="wrap">
  <header>
    <span class="kicker">Interactive · Plotly</span>
    <h1>Farm KPI dashboard</h1>
    <p class="lede">Headline farm KPIs rolled up from the My Farm Advisor EDA outputs:
      field count, acreage, average NDVI and rainfall, a soil health score, and
      sustainability indicators. Each KPI carries its own data coverage.</p>
  </header>
  {body}
  <footer>{footer}</footer>
</div>
</body>
</html>
"""


def build_dashboard(kpis: dict, fields, soil, pheno, series, weather, boundaries,
                    soil_metrics=None) -> str:
    growers = kpis["growers"]
    soil_fields = kpis["soil_fields"]
    ndvi_fields = kpis["ndvi_fields"]
    if soil_metrics is None:
        soil_metrics = soil_metric_table(fields, soil, series)

    seasonal = weather_seasonal_table(weather)
    outcome = weather_outcome_table(series, seasonal)

    kpi_panels = [
        _panel("Fields by grower", "Field count for each grower.",
               _fig_fields_acreage(kpis), "kpi_fields"),
        _panel("Acreage by grower", "Total field acreage per grower.",
               _fig_acreage(kpis), "kpi_acreage"),
        _panel(
            "Average NDVI by grower",
            "Mean of cloud-screened scene NDVI (bars) with the mean peak NDVI (diamonds). "
            "Only fields with downloaded scenes are covered.",
            _fig_ndvi(kpis), "kpi_ndvi"),
        _panel(
            "Average rainfall by grower",
            "Seasonal (Apr–Sep) and annual precipitation, per-field NASA POWER means.",
            _fig_rainfall(kpis), "kpi_rain"),
        _panel(
            "Soil health score by field",
            "Heuristic composite (/100) of organic matter, pH, CEC, available water, and erosion risk.",
            _fig_soil_health_by_field(kpis), "kpi_soil"),
        _panel(
            "Soil health sub-scores by grower",
            "Component sub-scores averaged per grower; only growers with soil data appear.",
            _fig_soil_radar(kpis), "kpi_soil_radar"),
        _panel(
            "Sustainability — rotation",
            "Rotation diversity (Shannon vs ln 5) and corn–soy balance (100 = even split).",
            _fig_sustainability_rotation(kpis), "kpi_sust_rot"),
        _panel(
            "Sustainability — soil quality",
            "Soil quality indicators per grower; only growers with soil data appear.",
            _fig_sustainability_soil(kpis), "kpi_sust_soil"),
        _panel(
            "Sustainability — water vs heat",
            "Seasonal rainfall against accumulated heat (GDD) for every field.",
            _fig_water_heat(fields, growers), "kpi_water_heat"),
    ]

    exploratory_panels = [
        _panel(
            "Soil pH distribution",
            "Distribution of topsoil pH across the fields with SSURGO soil data; the shaded "
            "band marks the 6.5–7.0 ideal range. Only fields with soil are covered.",
            _fig_soil_ph_distribution(kpis), "kpi_ph_dist"),
        _panel(
            "NDVI distribution by field",
            "Per-scene NDVI for every field with downloaded scenes (all years pooled here; "
            "the live app narrows this to one year). Only fields with scenes are covered.",
            _fig_ndvi_by_field(series), "kpi_ndvi_fields"),
        _panel(
            "Environmental correlations",
            "Pearson correlation among field environmental variables, computed on the "
            "complete-case fields. Small sample — read as exploratory.",
            _fig_env_correlation(fields, soil, pheno, series), "kpi_env_corr"),
        _panel(
            "Field ranking — seasonal rainfall",
            "Fields ranked by seasonal (Apr–Sep) rainfall; all fields with weather. The live "
            "app can rank by NDVI, soil health, or acreage instead.",
            _fig_field_ranking(fields, kpis["soil_scored"], series, "rainfall_seasonal"),
            "kpi_rank"),
    ]

    geospatial_panels = [
        '<section class="panel wide"><h2>Field map — data coverage</h2>'
        '<p class="note">Field centroids colored by grower; hover shows which layers '
        'are available. Schematic, not a tiled basemap.</p>'
        + _fig_div(_fig_map(fields, growers, soil_fields, ndvi_fields), "kpi_map")
        + '</section>',
        _panel(
            "Geospatial — soil health & texture",
            "Field polygons filled by soil health score, with dominant soil, drainage class, "
            "and texture (clay/sand) in hover. Filled fields are the six with SSURGO soil; "
            "the rest are outlined. Schematic map, no basemap tiles.",
            _fig_soil_map(fields, soil, boundaries), "kpi_soil_map"),
        _panel(
            "Geospatial — vegetation & environmental stress",
            "Field polygons filled by a documented environmental-stress score (water, heat, "
            "erosion, vegetation), with NDVI-variability markers for the six fields with "
            "scenes. Stress is relative and exploratory; schematic map, no basemap tiles.",
            _fig_stress_map(fields, soil, series, boundaries), "kpi_stress_map"),
    ]

    weather_panels = [
        _panel(
            "Weather — rainfall trends",
            "Monthly rainfall by year, averaged over the fields with weather (NASA POWER "
            "daily means); the shaded band is the Apr–Sep growing season and the dashed line "
            "is the five-year monthly mean. A multi-year trend that ignores the year selector.",
            _fig_weather_rainfall(weather), "kpi_weather_rain"),
        _panel(
            "Weather — climate anomalies",
            "Year × month precipitation and temperature anomalies against the 2021–2025 "
            "monthly record. This is a short-baseline deviation, not a 30-year climate norm; "
            "brown/green flags dry/wet months, blue/red cool/warm ones.",
            _fig_weather_anomalies(weather), "kpi_weather_anomaly"),
        _panel(
            "Weather — temperature & growing degree days",
            "Left: monthly mean temperature with the min–max range. Right: cumulative GDD "
            "(mean method, base 10 °C) by year over the Apr–Sep growing season, with the "
            "season mean marked. GDD accumulation tracks crop development pace.",
            _fig_weather_temp_gdd(weather), "kpi_weather_gdd"),
        _panel(
            "Weather — seasonal variability",
            "Seasonal (Apr–Sep) rainfall and GDD for every field-year, grouped by year. "
            "Each point is one field in one year (30 fields × 5 years); spread within and "
            "across years is production risk, and 2023 shows the dry/hot combination.",
            _fig_weather_variability(seasonal), "kpi_weather_var"),
        _panel(
            "Weather — conditions vs crop outcome",
            "Mean NDVI against seasonal rainfall and GDD for the matched field-years "
            "(six fields × five years, n = 30) with a linear fit. This is an exploratory "
            "link between environmental conditions and vegetation vigour, not a yield model.",
            _fig_weather_outcome(outcome), "kpi_weather_outcome"),
    ]

    soil_panels = [
        _panel(
            "Soil health — metric definitions",
            "How each of the five soil-health metrics is built, what it represents, its "
            "scale and direction, and how many fields it covers. All are documented "
            "heuristics over the pipeline's SSURGO and field outputs.",
            _fig_soil_metric_definitions(soil_metrics), "kpi_soil_defs", wide=True),
        _panel(
            "Soil health — five-metric scorecard",
            "Six fields with SSURGO soil × five metrics. Colour is a common concern scale "
            "(0 = best, 100 = most concern) so higher-is-better and higher-is-worse metrics "
            "share one ramp; the cell text is the metric's own score and hover shows its "
            "components.",
            _fig_soil_scorecard(soil_metrics), "kpi_soil_scorecard", wide=True),
        _panel(
            "Soil health — crop stress breakdown",
            "The four components that compose the Crop Stress Indicator for the six soil "
            "fields; each contributes a quarter of the mean, so the stack top is the "
            "indicator. Environmental pressure only — not pest, disease, or nutrient stress.",
            _fig_soil_stress_breakdown(soil_metrics), "kpi_soil_stress"),
        _panel(
            "Soil health — conservation & variability",
            "Conservation Priority (higher = more need) and Field Variability (higher = more "
            "heterogeneous) for the six soil fields; hover shows the components and the "
            "SSURGO map-unit spread.",
            _fig_soil_conservation_variability(soil_metrics), "kpi_soil_consvar"),
    ]

    findings_panel = _findings_block(key_findings(kpis, soil, soil_metrics, weather))

    sections = [
        {"title": "KPI", "cards": True, "panels": kpi_panels},
        {"title": "Exploratory Visualizations", "panels": exploratory_panels},
        {"title": "Geospatial Analysis", "panels": geospatial_panels},
        {"title": "Weather Health", "panels": weather_panels},
        {"title": "Soil Health", "panels": soil_panels},
        {"title": "Key findings", "panels": [findings_panel] if findings_panel else []},
    ]

    footer = (
        f"{kpis['overall']['fields']} fields · {kpis['overall']['growers']} growers · "
        "generated by <code>generate_farm_kpi_dashboard.py</code> · runtime artifact, not committed."
    )
    return _page(kpis, sections, footer)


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
    out_dir.mkdir(parents=True, exist_ok=True)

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

    fields = _load_fields(eda_dir)
    soil = _load_soil()
    pheno, series = _load_phenology(pheno_dir)
    weather = _load_weather()
    boundaries = _load_boundaries()

    kpis = compute_kpis(fields, soil, pheno, series)
    soil_metrics = soil_metric_table(fields, soil, series)
    html = build_dashboard(kpis, fields, soil, pheno, series, weather, boundaries,
                           soil_metrics=soil_metrics)
    (out_dir / "farm_kpi_dashboard.html").write_text(html, encoding="utf-8")

    seasonal = weather_seasonal_table(weather)
    outcome = weather_outcome_table(series, seasonal)
    baseline_years = (sorted(int(y) for y in seasonal["year"].unique())
                      if not seasonal.empty else [])

    metrics_out = {
        "overall": kpis["overall"],
        "per_grower": kpis["per_grower"],
        "field_soil_scores": kpis["field_soil_scores"],
        "soil_score_scales": {
            "organic_matter_ref_pct": OM_REF_PCT,
            "cec_ref_meq": CEC_REF,
            "available_water_ref_in": AWC_REF_IN,
            "ph_ideal_band": list(PH_IDEAL),
            "ph_penalty_per_unit": PH_PENALTY_PER_UNIT,
            "erosion_score": EROSION_SCORE,
            "shannon_max": round(SHANNON_MAX, 3),
        },
        "stress_scales": STRESS_SCALES,
        "soil_metric_scales": {
            "soil_health": {"min": 0, "max": 100, "direction": "higher_better"},
            "sustainability": {"min": 0, "max": 100, "direction": "higher_better"},
            "crop_stress": {"min": 0, "max": 100, "direction": "higher_worse"},
            "conservation_priority": {"min": 0, "max": 100,
                                      "direction": "higher_priority"},
            "field_variability": {"min": 0, "max": 100,
                                  "direction": "higher_more_variable"},
            "clay_cv_ref": CLAY_CV_REF,
            "awc_cv_ref": AWC_CV_REF,
            "ph_sd_ref": PH_SD_REF,
        },
        "soil_metric_coverage": soil_metric_coverage(soil_metrics),
        "soil_metric_means": soil_metric_means(soil_metrics),
        "soil_metrics": _json_records(soil_metrics),
        "weather_context": {
            "gdd_base_c": GDD_BASE_C,
            "season_months": list(WEATHER_SEASON_MONTHS),
            "anomaly_baseline_years": baseline_years,
            "outcome_field_years": int(len(outcome)),
        },
    }
    (out_dir / "farm_kpi_metrics.json").write_text(
        json.dumps(metrics_out, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    inputs = [
        {"kind": "field_eda", "path": _rel(eda_dir / "field_metrics.csv"),
         "sha256": _sha256(eda_dir / "field_metrics.csv")},
        {"kind": "phenology", "path": _rel(pheno_dir / "field_phenology_metrics.csv"),
         "sha256": _sha256(pheno_dir / "field_phenology_metrics.csv")},
        {"kind": "soil", "count": int(len(soil)),
         "files": sorted({p for p in soil["_path"].tolist()}) if not soil.empty else []},
        {"kind": "weather", "count": int(weather["field_id"].nunique()) if not weather.empty else 0,
         "files": sorted({p for p in weather["_path"].tolist()}) if not weather.empty else []},
        {"kind": "boundaries", "count": int(len(boundaries)),
         "files": sorted({b["path"] for b in boundaries.values()})},
    ]

    artifacts = [
        {"file": "farm_kpi_dashboard.html", "kind": "page",
         "story": "Interactive KPI dashboard grouped into five named sections (KPI, Exploratory Visualizations, Geospatial Analysis, Weather Health, Soil Health) plus a closing Key findings narrative. KPI covers field count, acreage, NDVI, rainfall, soil health, and sustainability; Exploratory covers pH distribution, NDVI by field, correlations, and ranking; Geospatial covers the soil-health/texture and NDVI-variability/environmental-stress maps; Weather Health covers rainfall trends, climate anomalies, temperature/GDD, seasonal variability, and the weather-to-NDVI outcome; Soil Health covers metric definitions, the five-metric scorecard, the crop-stress breakdown, and conservation/variability; Key findings reports the data-derived narrative."},
        {"file": "farm_kpi_metrics.json", "kind": "table",
         "story": "Computed KPI values, per grower and overall, with the soil-score and soil-metric scales, soil-metric coverage and per-field values, and weather-analysis context."},
    ]
    manifest = {
        "action": "farm_kpi_dashboard",
        "params": {"run_name": args.run_name},
        "inputs": inputs,
        "artifacts": [{**a, "path": str(out_dir / a["file"])} for a in artifacts],
        "kpis": kpis["overall"],
        "caveats": CAVEATS,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    share_dir = Path(args.share_dir).expanduser().resolve() if args.share_dir else None
    if share_dir:
        share_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out_dir / "farm_kpi_dashboard.html", share_dir / "farm_kpi_dashboard.html")

    missing = [a["file"] for a in artifacts if not (out_dir / a["file"]).exists()]
    if missing:
        raise SystemExit("artifact check failed; missing: " + ", ".join(missing))

    print(json.dumps({
        "action": "farm_kpi_dashboard",
        "output_dir": str(out_dir),
        "share_dir": str(share_dir) if share_dir else None,
        "fields": kpis["overall"]["fields"],
        "growers": kpis["overall"]["growers"],
        "avg_ndvi": kpis["overall"]["ndvi_scene_mean"],
        "avg_rainfall_mm": kpis["overall"]["rainfall_seasonal_mm"],
        "avg_soil_health": kpis["overall"]["soil_health_mean"],
        "files": [a["file"] for a in artifacts] + ["manifest.json"],
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
