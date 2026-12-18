#!/usr/bin/env python3
"""Farm KPI dashboard as a local Plotly Dash app.

A live companion to the static sustainability dashboard. It serves the same KPI
cards (the Sustainability Index and its levers, plus coverage) and every figure
from the same EDA outputs, but as a running Dash server with grower, year, and
ranking-metric callbacks that recompute the cards and every figure. Besides the
sustainability scorecard and per-grower panels it includes exploratory panels:
soil pH distribution, NDVI distribution by field, environmental correlations, and
a field ranking; a soil health section (metric definitions, a five-metric
scorecard, a crop-stress breakdown, and conservation/variability); a multi-year
weather analysis section (rainfall trends, climate anomalies, temperature/GDD,
seasonal variability, and a weather-to-NDVI outcome panel); plus two geospatial
maps (sustainability/soil, and NDVI variability/environmental stress). A closing
**Key findings** section tells the sustainability story: the headline index, what
drives it, where to act, climate resilience, the soil foundation, and the
coverage gaps.

The panels are grouped under five named sections, in order - KPI, Exploratory
Visualizations, Geospatial Analysis, Weather Health, Soil Health - with the
closing Key findings narrative last. The grouping is presentational: it makes the
existing panel families explicit and does not change any figure or its inputs.
The section list lives in SECTIONS; PANELS and GRAPH_IDS are derived from it.

This is an opt-in, local/dev-only app: it binds 127.0.0.1 by default, has no
authentication, and is meant to be run on the machine that holds the runtime data
tree. It reads data the pipeline has already written and downloads nothing.

The KPI math and figure builders are shared with the static generator through
scripts/lib/farm_kpi.py, so both surfaces show identical numbers.

Year scope: only the NDVI panels (the per-grower NDVI bar, the NDVI-by-field box,
the NDVI-variability markers on the stress map, the vegetation component of the
stress score, and the map's NDVI-coverage legend) change with the year selector,
because phenology is the only per-year product. Field count, acreage, and rainfall
are single-epoch field metrics, and soil has no year. The soil-health section uses
the pooled all-year NDVI for its vegetation component, so it is year-independent
too. The weather analysis and the monthly rainfall trend are multi-year by design,
so they ignore the year selector.

Inputs (read from the canonical runtime tree, never downloaded here):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-eda/output/<run-name>/field_metrics.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/
  field_phenology_metrics.csv, seasonal_series.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/soil/ssurgo_summary.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/boundary/field_boundary.geojson

Usage:
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
  python farm_kpi_dash_app.py --run-name assignment-3 --host 127.0.0.1 --port 8050
"""

from __future__ import annotations

import argparse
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

import pandas as pd  # noqa: E402
from dash import Dash, Input, Output, dcc, html  # noqa: E402

_SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS))
sys.path.insert(0, str(_SCRIPTS / "lib"))

from farm_kpi import (  # noqa: E402
    DATA_ROOT,
    RANKING_METRICS,
    _fig_acreage,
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
    _fig_sustainability_index,
    _fig_sustainability_rotation,
    _fig_sustainability_soil,
    _fig_water_heat,
    _fig_weather_anomalies,
    _fig_weather_outcome,
    _fig_weather_rainfall,
    _fig_weather_temp_gdd,
    _fig_weather_variability,
    _fmt,
    _load_boundaries,
    _load_fields,
    _load_phenology,
    _load_soil,
    _load_weather,
    _soil_variability,
    compute_kpis,
    key_findings,
    soil_metric_table,
    sustainability_summary,
    weather_outcome_table,
    weather_seasonal_table,
)

GRAPH_CONFIG = {"displaylogo": False, "responsive": True}
GRAPH_STYLE = {"width": "100%"}

# Panel definitions grouped into the dashboard's named sections. Each panel is
# (graph_id, title, note, wide); the figure itself is built per selection by
# build_figure() below.
SECTIONS = [
    ("KPI", [
        ("g-sust-index", "Sustainability Index by field",
         "Per-field Sustainability Index (/100), highest at top, coloured by grower. The "
         "index is the mean of the rotation, balance, climate, and soil levers, so every "
         "field is scored; hover lists the lever components.", True),
        ("g-sust-rot", "Sustainability — rotation",
         "Rotation diversity (Shannon vs ln 5) and corn–soy balance (100 = even split) per "
         "grower — the two rotation levers behind the index.", False),
        ("g-sust-soil", "Sustainability — soil quality",
         "Soil quality indicators per grower; only growers with soil data appear.", False),
        ("g-water-heat", "Sustainability — water vs heat",
         "Seasonal rainfall against accumulated heat (GDD) for every field — the climate "
         "exposure behind the climate-balance lever.", False),
        ("g-fields", "Fields by grower", "Operation context: field count for each grower.", False),
        ("g-acreage", "Acreage by grower", "Operation context: total field acreage per grower.",
         False),
        ("g-ndvi", "Average NDVI by grower",
         "Mean of cloud-screened scene NDVI (bars) with the mean peak NDVI (diamonds). "
         "This is the only panel the year selector changes; only fields with downloaded "
         "scenes are covered.", False),
        ("g-rain", "Average rainfall by grower",
         "Seasonal (Apr–Sep) and annual precipitation, per-field NASA POWER means — "
         "context for the climate lever.", False),
        ("g-soil", "Soil health score by field",
         "Heuristic composite (/100) of organic matter, pH, CEC, available water, and erosion "
         "risk — the soil lever of the index.", False),
        ("g-soil-radar", "Soil health sub-scores by grower",
         "Component sub-scores averaged per grower; only growers with soil data appear.", False),
    ]),
    ("Exploratory Visualizations", [
        ("g-ph-dist", "Soil pH distribution",
         "Distribution of topsoil pH across the selected fields with soil; the shaded band "
         "marks the 6.5–7.0 ideal range. Only fields with soil are covered.", False),
        ("g-ndvi-fields", "NDVI distribution by field",
         "Per-scene NDVI for each selected field with scenes, for the selected year. Only "
         "fields with downloaded scenes are covered.", False),
        ("g-corr", "Environmental correlations",
         "Pearson correlation among field environmental variables for the current selection. "
         "Small sample — read as exploratory.", False),
        ("g-rank", "Field ranking",
         "Fields ranked by the chosen metric (largest at top).", False),
    ]),
    ("Geospatial Analysis", [
        ("g-map", "Field map — data coverage",
         "Field centroids colored by grower; hover shows which layers are available. "
         "Schematic, not a tiled basemap.", True),
        ("g-soil-map", "Geospatial — sustainability & soil",
         "Field polygons filled by the Sustainability Index, with dominant soil, drainage "
         "class, texture, and soil-health detail in hover. Every scored field is filled; the "
         "six SSURGO fields carry the soil detail. Schematic map, no basemap tiles.", True),
        ("g-stress-map", "Geospatial — vegetation & environmental stress",
         "Field polygons filled by a documented environmental-stress score (water, heat, "
         "erosion, vegetation), with NDVI-variability markers for the fields with scenes. "
         "Stress is relative and exploratory; schematic map, no basemap tiles.", True),
    ]),
    ("Weather Health", [
        ("g-weather-rain", "Weather — rainfall trends",
         "Monthly rainfall by year, averaged over the selected fields; the shaded band is the "
         "Apr–Sep growing season and the dashed line is the five-year monthly mean. A multi-year "
         "trend that ignores the year selector.", False),
        ("g-weather-anomaly", "Weather — climate anomalies",
         "Year × month precipitation and temperature anomalies against the 2021–2025 monthly "
         "record for the selected fields. A short-baseline deviation, not a 30-year climate norm.",
         False),
        ("g-weather-gdd", "Weather — temperature & growing degree days",
         "Left: monthly mean temperature with the min–max range. Right: cumulative GDD "
         "(mean method, base 10 °C) by year over the Apr–Sep growing season. GDD accumulation "
         "tracks crop development pace.", False),
        ("g-weather-var", "Weather — seasonal variability",
         "Seasonal (Apr–Sep) rainfall and GDD for every selected field-year, grouped by year; "
         "spread within and across years is production risk.", False),
        ("g-weather-outcome", "Weather — conditions vs crop outcome",
         "Mean NDVI against seasonal rainfall and GDD for the matched field-years (six fields × "
         "five years, n = 30) with a linear fit. Exploratory, not a yield model; ignores the "
         "year selector.", False),
    ]),
    ("Soil Health", [
        ("g-soil-defs", "Soil health — metric definitions",
         "How each of the five soil-health metrics is built, what it represents, its scale "
         "and direction, and its coverage. Documented heuristics over SSURGO and field data.",
         True),
        ("g-soil-scorecard", "Soil health — five-metric scorecard",
         "Six fields with SSURGO soil × five metrics. Colour is a common concern scale "
         "(0 = best, 100 = most concern); cell text is the metric's own score and hover shows "
         "its components.", True),
        ("g-soil-stress", "Soil health — crop stress breakdown",
         "The four components that compose the Crop Stress Indicator for the six soil fields; "
         "each contributes a quarter of the mean, so the stack top is the indicator. "
         "Environmental pressure only — not pest, disease, or nutrient stress.", False),
        ("g-soil-consvar", "Soil health — conservation & variability",
         "Conservation Priority (higher = more need) and Field Variability (higher = more "
         "heterogeneous) for the six soil fields; hover shows the components and the SSURGO "
         "map-unit spread.", False),
    ]),
]
PANELS = [panel for _, panels in SECTIONS for panel in panels]
GRAPH_IDS = [p[0] for p in PANELS]


# --------------------------------------------------------------------------- #
# filtering + figure selection
# --------------------------------------------------------------------------- #


def _filter_growers(frame: pd.DataFrame, column: str, growers: list[str]) -> pd.DataFrame:
    if frame is None or frame.empty or column not in frame.columns:
        return frame
    return frame[frame[column].isin(growers)]


def _filter_year(frame: pd.DataFrame, year) -> pd.DataFrame:
    if frame is None or frame.empty or "year" not in frame.columns or year is None:
        return frame
    return frame[frame["year"] == year]


def selection_frames(growers: list[str], year) -> dict:
    """Subset the loaded data for the current grower/year selection."""
    fields_f = _filter_growers(FIELDS, "grower_slug", growers)
    soil_f = _filter_growers(SOIL, "grower_slug", growers)
    pheno_f = _filter_year(_filter_growers(PHENO, "grower", growers), year)
    series_f = _filter_year(_filter_growers(SERIES, "grower", growers), year)
    weather_f = _filter_growers(WEATHER, "grower_slug", growers)  # multi-year trend
    series_all = _filter_growers(SERIES, "grower", growers)
    kpis = compute_kpis(fields_f, soil_f, pheno_f, series_f)
    # Soil metrics use the pooled (all-year) NDVI, so they ignore the year selector.
    soil_metrics = soil_metric_table(fields_f, soil_f, series_all,
                                     variability=SOIL_VARIABILITY)
    return {
        "fields": fields_f, "soil": soil_f, "pheno": pheno_f, "series": series_f,
        "series_all": series_all, "soil_metrics": soil_metrics,
        "summary": sustainability_summary(soil_metrics),
        "weather": weather_f, "growers": list(growers), "kpis": kpis,
        "boundaries": BOUNDARIES,
    }


def build_figure(graph_id: str, sel: dict, rank_metric: str = "rainfall_seasonal"):
    kpis = sel["kpis"]
    fields_f = sel["fields"]
    growers = kpis["growers"]
    if graph_id == "g-fields":
        return _fig_fields_acreage(kpis)
    if graph_id == "g-acreage":
        return _fig_acreage(kpis)
    if graph_id == "g-ndvi":
        return _fig_ndvi(kpis)
    if graph_id == "g-rain":
        return _fig_rainfall(kpis)
    if graph_id == "g-soil":
        return _fig_soil_health_by_field(kpis)
    if graph_id == "g-soil-radar":
        return _fig_soil_radar(kpis)
    if graph_id == "g-sust-index":
        return _fig_sustainability_index(sel["soil_metrics"], growers)
    if graph_id == "g-sust-rot":
        return _fig_sustainability_rotation(kpis)
    if graph_id == "g-sust-soil":
        return _fig_sustainability_soil(kpis)
    if graph_id == "g-water-heat":
        return _fig_water_heat(fields_f, growers)
    if graph_id == "g-soil-defs":
        return _fig_soil_metric_definitions(sel["soil_metrics"])
    if graph_id == "g-soil-scorecard":
        return _fig_soil_scorecard(sel["soil_metrics"])
    if graph_id == "g-soil-stress":
        return _fig_soil_stress_breakdown(sel["soil_metrics"])
    if graph_id == "g-soil-consvar":
        return _fig_soil_conservation_variability(sel["soil_metrics"])
    if graph_id == "g-ph-dist":
        return _fig_soil_ph_distribution(kpis)
    if graph_id == "g-ndvi-fields":
        return _fig_ndvi_by_field(sel["series"])
    if graph_id == "g-weather-rain":
        return _fig_weather_rainfall(sel["weather"])
    if graph_id == "g-weather-anomaly":
        return _fig_weather_anomalies(sel["weather"])
    if graph_id == "g-weather-gdd":
        return _fig_weather_temp_gdd(sel["weather"])
    if graph_id == "g-weather-var":
        return _fig_weather_variability(weather_seasonal_table(sel["weather"]))
    if graph_id == "g-weather-outcome":
        seasonal = weather_seasonal_table(sel["weather"])
        return _fig_weather_outcome(weather_outcome_table(sel["series_all"], seasonal))
    if graph_id == "g-corr":
        return _fig_env_correlation(sel["fields"], sel["soil"], sel["pheno"], sel["series"])
    if graph_id == "g-rank":
        return _fig_field_ranking(sel["fields"], kpis["soil_scored"], sel["series"], rank_metric)
    if graph_id == "g-map":
        return _fig_map(fields_f, growers, kpis["soil_fields"], kpis["ndvi_fields"])
    if graph_id == "g-soil-map":
        return _fig_soil_map(fields_f, sel["soil"], sel["boundaries"], sel["soil_metrics"])
    if graph_id == "g-stress-map":
        return _fig_stress_map(fields_f, sel["soil"], sel["series"], sel["boundaries"])
    raise KeyError(graph_id)


def kpi_cards(kpis: dict, summary: dict | None = None) -> list:
    """The six-card sustainability scorecard, mirroring the static page."""
    o = kpis["overall"]
    s = summary or {}
    soil_fields = s.get("soil_fields")
    if soil_fields is None:
        soil_fields = o.get("soil_fields")
    cards = [
        ("Sustainability Index", _fmt(s.get("sustainability"), 1),
         "composite of rotation, climate, and soil levers · /100"),
        ("Soil health score", _fmt(s.get("soil_health"), 1),
         f"organic matter, pH, CEC, water, erosion · {_fmt(soil_fields)} fields with soil"),
        ("Rotation diversity", _fmt(s.get("rotation_diversity"), 1),
         "Shannon vs ln 5 · /100 · higher is a broader rotation"),
        ("Conservation Priority", _fmt(s.get("conservation_priority"), 1),
         "higher = more need · /100 · soil fields"),
        ("Climate balance", _fmt(s.get("climate_balance"), 1),
         "100 − mean water and heat stress · /100"),
        ("Coverage", f"{_fmt(s.get('scored'))}/{_fmt(s.get('fields') or o['fields'])}",
         f"fields scored · {o['growers']} growers · {_fmt(soil_fields)} with soil"),
    ]
    return [
        html.Div(className="kpi", children=[
            html.Span(label, className="kpi-label"),
            html.Span(value, className="kpi-value"),
            html.Span(meta, className="kpi-meta"),
        ])
        for label, value, meta in cards
    ]


# --------------------------------------------------------------------------- #
# data + options (loaded once at startup)
# --------------------------------------------------------------------------- #


FIELDS = _load_fields(DATA_ROOT / "eda" / "field-eda" / "output" / "assignment-2")
SOIL = _load_soil()
PHENO, SERIES = _load_phenology(
    DATA_ROOT / "eda" / "ndvi-phenology-eda" / "output" / "assignment-3"
)
WEATHER = _load_weather()
BOUNDARIES = _load_boundaries()
SOIL_VARIABILITY = _soil_variability(SOIL)

GROWERS = sorted(str(g) for g in FIELDS["grower_slug"].dropna().unique())
_years: set[int] = set()
for _frame in (PHENO, SERIES):
    if _frame is not None and not _frame.empty and "year" in _frame.columns:
        _years.update(int(y) for y in _frame["year"].dropna().unique())
YEARS = sorted(_years)
DEFAULT_YEAR = YEARS[-1] if YEARS else None


# --------------------------------------------------------------------------- #
# layout
# --------------------------------------------------------------------------- #


def _controls() -> html.Div:
    return html.Div(className="controls", children=[
        html.Div(className="control", children=[
            html.Label("Growers", className="control-label"),
            dcc.Dropdown(
                id="grower-select", multi=True,
                options=[{"label": g, "value": g} for g in GROWERS],
                value=GROWERS, clearable=False,
            ),
        ]),
        html.Div(className="control", children=[
            html.Label("Year (NDVI panels)", className="control-label"),
            dcc.Dropdown(
                id="year-select", clearable=False,
                options=[{"label": str(y), "value": y} for y in YEARS],
                value=DEFAULT_YEAR,
            ),
        ]),
        html.Div(className="control", children=[
            html.Label("Rank fields by", className="control-label"),
            dcc.Dropdown(
                id="rank-metric", clearable=False,
                options=[{"label": label, "value": key} for key, label in RANKING_METRICS],
                value=RANKING_METRICS[0][0],
            ),
        ]),
    ])


def findings_children(sel: dict) -> list:
    """Data-derived Key findings block for the current grower/year selection."""
    sections = key_findings(sel["kpis"], sel["soil"], sel["soil_metrics"], sel["weather"])
    children: list = []
    for section in sections:
        children.append(html.H3(section["title"]))
        children.append(html.Ul([html.Li(bullet) for bullet in section["bullets"]]))
    return children


def _panel_div(sel: dict, panel: tuple) -> html.Div:
    graph_id, title, note, wide = panel
    return html.Div(
        className="panel wide" if wide else "panel",
        children=[
            html.H2(title),
            html.P(note, className="note"),
            dcc.Graph(id=graph_id, figure=build_figure(graph_id, sel),
                      config=GRAPH_CONFIG, style=GRAPH_STYLE),
        ],
    )


def build_layout(sel: dict) -> html.Div:
    sections = []
    for title, panels in SECTIONS:
        children = [html.H2(title, className="section-title")]
        if title == "KPI":
            children.append(html.Div(id="kpi-cards", className="kpis",
                                     children=kpi_cards(sel["kpis"], sel.get("summary"))))
        children.append(html.Div(className="grid",
                                 children=[_panel_div(sel, panel) for panel in panels]))
        sections.append(html.Section(className="section", children=children))
    sections.append(html.Section(className="section", children=[
        html.H2("Key findings", className="section-title"),
        html.Div(className="grid", children=[
            html.Div(className="panel wide", children=[
                html.P("The sustainability narrative behind the panels: the headline index, "
                       "what drives it, where to act, climate resilience, the soil foundation, "
                       "and the coverage gaps. Derived from the same data as the panels; read "
                       "the soil and correlation statements as exploratory.",
                       className="note"),
                html.Div(id="findings-body", children=findings_children(sel)),
            ]),
        ]),
    ]))
    return html.Div(className="wrap", children=[
        html.Header(children=[
            html.Span("Live · Plotly Dash", className="kicker"),
            html.H1("Sustainability dashboard"),
            html.P("How sustainable is this operation, what drives it, and where should we act? "
                   "The Sustainability Index is a composite of four levers — rotation diversity, "
                   "rotation balance, climate resilience, and soil health — and Conservation "
                   "Priority flags where intervention earns the most. Each KPI carries its own "
                   "data coverage. Local/dev app — no authentication.", className="lede"),
        ]),
        _controls(),
        *sections,
        html.Footer(children=[
            "Generated by farm_kpi_dash_app.py · local/dev only · runtime artifact, not committed."
        ]),
    ])


def create_app() -> Dash:
    initial = selection_frames(GROWERS, DEFAULT_YEAR)
    app = Dash(__name__, title="My Farm Advisor — Sustainability dashboard")
    app.index_string = _INDEX_STRING
    app.layout = build_layout(initial)

    @app.callback(
        [Output("kpi-cards", "children"), Output("findings-body", "children")]
        + [Output(gid, "figure") for gid in GRAPH_IDS],
        [Input("grower-select", "value"), Input("year-select", "value"),
         Input("rank-metric", "value")],
    )
    def _update(growers, year, rank_metric):
        growers = growers or []
        sel = selection_frames(growers, year)
        return ([kpi_cards(sel["kpis"], sel.get("summary")), findings_children(sel)]
                + [build_figure(gid, sel, rank_metric) for gid in GRAPH_IDS])

    return app


_INDEX_STRING = """<!DOCTYPE html>
<html>
  <head>
    {%metas%}
    <title>{%title%}</title>
    {%favicon%}
    <style>
      :root { --bg:#0f1410; --panel:#161d17; --line:#26332a; --text:#e8efe9; --muted:#9db3a3; --accent:#7bc96f; }
      * { box-sizing:border-box; }
      body { margin:0; padding:36px 20px 64px; background:radial-gradient(1200px 600px at 20% -10%, #1c2a1e 0%, var(--bg) 55%);
        color:var(--text); font:15px/1.55 ui-sans-serif,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }
      .wrap { max-width:1180px; margin:0 auto; }
      header { margin-bottom:22px; }
      .kicker { display:inline-block; font-size:12px; letter-spacing:.14em; text-transform:uppercase; color:var(--accent);
        border:1px solid var(--line); border-radius:999px; padding:5px 12px; margin-bottom:14px; }
      h1 { font-size:28px; margin:0 0 8px; letter-spacing:-.02em; }
      p.lede { color:var(--muted); margin:0; max-width:82ch; }
      .section { margin:30px 0 0; }
      .section-title { font-size:19px; margin:0 0 12px; letter-spacing:-.01em;
        border-bottom:1px solid var(--line); padding-bottom:8px; }
      .controls { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:14px; margin:20px 0 4px; }
      .control { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:12px 14px; }
      .control-label { display:block; font-size:12px; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); margin-bottom:6px; }
      .kpis { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; margin:0 0 14px; }
      .kpi { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:14px 16px; }
      .kpi-label { display:block; font-size:12px; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); }
      .kpi-value { display:block; font-size:30px; font-weight:700; margin:6px 0 2px; letter-spacing:-.02em; }
      .kpi-meta { display:block; font-size:12px; color:var(--muted); }
      .grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; }
      .panel { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:16px 18px; margin:0; }
      .panel.wide { grid-column:1 / -1; }
      .panel h2 { font-size:15px; margin:0 0 4px; }
      .panel h3 { font-size:13px; margin:14px 0 4px; color:var(--accent); letter-spacing:.02em; }
      .panel ul { margin:0; padding-left:18px; }
      .panel li { margin:3px 0; font-size:13px; }
      .panel .note { color:var(--muted); font-size:13px; margin:0 0 10px; }
      footer { margin-top:34px; padding-top:16px; border-top:1px solid var(--line); color:var(--muted); font-size:13px; }
      /* Dash dropdown surface, kept legible on the dark background */
      .Select-control, .Select-menu-outer, .VirtualizedSelectFocusedOption { background:var(--panel) !important; }
      @media (max-width:820px) { .controls,.kpis,.grid { grid-template-columns:1fr; } }
    </style>
    {%css%}
  </head>
  <body>
    {%app_entry%}
    <footer>
      {%config%}
      {%scripts%}
      {%renderer%}
    </footer>
  </body>
</html>"""


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=None,
                        help="Runtime data root; defaults to $DATA_PIPELINE_DATA_ROOT")
    parser.add_argument("--run-name", default=None,
                        help="Run name (informational; data dirs default to assignment-2/3)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8050, help="Bind port (default 8050)")
    parser.add_argument("--debug", action="store_true", help="Enable Dash debug mode")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    app = create_app()
    print(f"[farm_kpi_dash_app] serving on http://{args.host}:{args.port} "
          f"({len(GROWERS)} growers, years {YEARS or 'n/a'}) — local/dev, no auth")
    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
