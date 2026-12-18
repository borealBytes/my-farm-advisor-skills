"""Shared farm-KPI loading, computation, and Plotly figures.

Single source of truth for the farm sustainability dashboard used by both the
static HTML generator (``generate_farm_kpi_dashboard.py`` /
``generate_grower_kpi_dashboard.py``) and the optional local Plotly Dash app
(``farm_kpi_dash_app.py``). This module reads the CSVs the pipeline has already
written and returns figures and KPI values; it downloads nothing and writes
nothing.

The KPI definitions, the Sustainability Index and its levers, the soil-health
heuristic scales, and the figure builders here are shared by both dashboard
surfaces so they can never drift apart.

Inputs (read from the canonical runtime tree, never downloaded here):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-eda/output/<run-name>/
  field_metrics.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/
  field_phenology_metrics.csv, seasonal_series.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/soil/ssurgo_summary.csv
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
from plotly.subplots import make_subplots

try:  # Imported as a top-level module from scripts/lib on sys.path.
    from paths import DATA_ROOT, GROWERS_ROOT
except ImportError:  # Imported as part of the scripts.lib package.
    from .paths import DATA_ROOT, GROWERS_ROOT


GROWER_COLORS = ["#1F4E79", "#2E8B57", "#B07A1E", "#7A4E9E", "#B5484A"]
CROP_COLORS = {
    "Corn": "#E8B33A",
    "Soybeans": "#4E9F3D",
    "Winter Wheat": "#D8B26A",
    "Alfalfa": "#8E6BBE",
    "Grass/Pasture": "#A3C585",
    "Other": "#9E9E9E",
    "Unknown": "#C9C9C9",
}
SOIL_SOURCE_LABEL = "ssurgo"

# Soil-health sub-score reference scales (documented heuristic, not agronomic limits).
OM_REF_PCT = 5.0            # organic matter at/above this scores 100
CEC_REF = 30.0              # CEC (meq/100g) at/above this scores 100
AWC_REF_IN = 6.0            # available water storage (in) at/above this scores 100
PH_IDEAL = (6.5, 7.0)       # ideal pH band
PH_PENALTY_PER_UNIT = 40.0  # score lost per pH unit outside the band
EROSION_SCORE = {"low": 100.0, "moderate": 60.0, "high": 30.0}
SHANNON_MAX = float(np.log(5.0))  # max Shannon for a 5-class rotation window

CAVEATS = [
    "Field count, acreage, and rainfall cover all fields; NDVI and soil cover only fields with downloaded data, so each KPI is labelled with its own coverage.",
    "The soil health score is a documented heuristic composite of SSURGO components, not a validated agronomic index.",
    "Erosion risk is 'moderate' for every field with soil data and pH constraint is 'none' here, so those sub-scores do not vary in this sample.",
    "Average NDVI is the mean of cloud-screened scene values; it is a greenness index, not a biophysical crop variable.",
    "Average rainfall uses the per-field NASA POWER means the field EDA wrote; fields sharing a weather cell are not independent samples.",
    "Sustainability scores use reference scales (Shannon ln(5), 5% organic matter) for display; they are context, not targets.",
    "ne-grower has boundaries and weather but no downloaded NDVI or soil, so its NDVI and soil KPIs are reported as missing.",
    "The soil pH distribution and environmental correlation panels cover only the fields with soil and NDVI data here (six fields), so they are exploratory, not statistical.",
    "The geospatial maps are schematic (no basemap tiles): soil-health and texture fills cover the six fields with SSURGO soil, NDVI-variability markers the six fields with scenes, and the environmental-stress score is a documented heuristic over the available components, so it is relative and exploratory.",
    "The weather analysis is multi-year (2021–2025) and ignores the year selector; anomalies are relative to the five-year monthly record here, not a 30-year climate norm, so they flag deviations from this short baseline rather than long-run climate anomalies.",
    "Weather panels cover all 30 fields from NASA POWER daily means; fields sharing a weather cell are not independent samples. The weather→NDVI panel covers only the six fields with scenes (30 field-years) and is exploratory, not a yield model.",
    "The five soil-health metrics are documented heuristics. Soil Health, Conservation Priority, and Field Variability cover only the six fields with SSURGO soil; Conservation Priority is a relative prioritisation, not a cost-benefit model.",
    "The Crop Stress Indicator covers all fields from the components each one has but is not pest, disease, or nutrient stress. Its breakdown panel shows the six soil fields, where all four components exist.",
    "Field Variability Rating measures within-field soil heterogeneity from SSURGO map units and topsoil properties; it is not temporal NDVI or yield variability.",
]

# Exploratory-panel helpers (shared by the static page and the Dash app).
YEAR_COLORS = ["#1F4E79", "#2E8B57", "#B07A1E", "#7A4E9E", "#B5484A"]
MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ENV_CORR_LABELS = {
    "seasonal_precip_mean_mm": "Seasonal rain (mm)",
    "annual_precip_mean_mm": "Annual rain (mm)",
    "gdd_seasonal_mean": "Seasonal GDD",
    "cdl_rotation_shannon": "Rotation diversity",
    "avg_om_pct": "Organic matter (%)",
    "avg_ph": "Soil pH",
    "avg_cec": "CEC",
    "total_aws_inches": "Available water (in)",
    "avg_clay_pct": "Clay (%)",
    "avg_sand_pct": "Sand (%)",
    "peak_ndvi": "Peak NDVI",
    "mean_ndvi": "Mean NDVI",
}
# Field-ranking metrics: (key, dropdown label). Default is seasonal rainfall.
RANKING_METRICS = [
    ("rainfall_seasonal", "Seasonal rainfall"),
    ("acreage", "Acreage"),
    ("ndvi", "Mean NDVI"),
    ("soil_health", "Soil health"),
]

# Geospatial / environmental-stress reference scales (documented heuristics).
# A field scores 0 stress at/below the "good" bound and 100 at/above the "bad" bound.
WATER_WET_MM = 600.0        # seasonal rain at/above this = no water stress
WATER_DRY_MM = 420.0        # seasonal rain at/below this = full water stress
HEAT_LOW_GDD = 1600.0       # seasonal GDD at/below this = no heat stress
HEAT_HIGH_GDD = 2200.0      # seasonal GDD at/above this = full heat stress
EROSION_STRESS = {"low": 0.0, "moderate": 40.0, "high": 70.0}
VEG_LOW_NDVI = 0.2          # mean NDVI at/below this = full vegetation stress
VEG_HIGH_NDVI = 0.5         # mean NDVI at/above this = no vegetation stress
STRESS_SCALES = {
    "water_wet_mm": WATER_WET_MM,
    "water_dry_mm": WATER_DRY_MM,
    "heat_low_gdd": HEAT_LOW_GDD,
    "heat_high_gdd": HEAT_HIGH_GDD,
    "erosion_stress": EROSION_STRESS,
    "veg_low_ndvi": VEG_LOW_NDVI,
    "veg_high_ndvi": VEG_HIGH_NDVI,
}
SOIL_MAP_SCALE = "YlGn"       # low soil health -> pale, high -> green
STRESS_MAP_SCALE = "RdYlGn_r"  # low stress -> green, high -> red

# Weather-analysis conventions (match the field EDA: mean-method GDD, base 10 C,
# Apr-Sep season totals) so the panels reconcile with gdd_seasonal_mean.
GDD_BASE_C = 10.0
WEATHER_SEASON_MONTHS = (4, 9)
ANOMALY_PRECIP_SCALE = "BrBG"    # brown = dry, green = wet
ANOMALY_TEMP_SCALE = "RdBu_r"    # blue = cool, red = warm

# Soil-health section: five composite metrics (documented heuristics) and the
# within-field variability reference scales.
SOIL_METRIC_KEYS = [
    "soil_health", "sustainability", "crop_stress",
    "conservation_priority", "field_variability",
]
CLAY_CV_REF = 0.50   # within-field clay CV at/above this = maximum variability
AWC_CV_REF = 0.20    # within-field available-water CV at/above this
PH_SD_REF = 0.70     # within-field pH standard deviation at/above this
SOIL_CONCERN_SCALE = "YlOrRd"  # 0 = best/least concern, 100 = most concern

# One row per metric: ``concern`` says how to orient the scorecard colour
# (invert = higher is better, direct = higher already means more concern).
SOIL_METRIC_DEFS = [
    {
        "key": "soil_health",
        "label": "Soil Health Score",
        "short": "Soil health",
        "concern": "invert",
        "build": "Mean of five sub-scores: organic matter / 5 %, pH inside 6.5-7.0 "
                 "(100, minus 40 per unit outside), CEC / 30 meq, available water / "
                 "6 in, and erosion risk (low 100 / moderate 60 / high 30).",
        "represents": "Inherent fertility and physical quality of the topsoil: "
                      "organic matter, pH, nutrient exchange, water storage, and "
                      "erosion.",
        "scale": "0-100 · higher is better",
    },
    {
        "key": "sustainability",
        "label": "Sustainability Index",
        "short": "Sustainability",
        "concern": "invert",
        "build": "Mean of rotation diversity (Shannon / ln 5), corn-soy balance "
                 "(1 - |corn share - 0.5| x 2), climate balance (100 - mean "
                 "water/heat stress), and soil health where soil data exists.",
        "represents": "Whether rotation, climate exposure, and soil condition "
                      "together support long-term productivity; a management-context "
                      "score.",
        "scale": "0-100 · higher is better",
    },
    {
        "key": "crop_stress",
        "label": "Crop Stress Indicator",
        "short": "Crop stress",
        "concern": "direct",
        "build": "Mean of water stress (seasonal rain vs 600/420 mm), heat stress "
                 "(GDD vs 1600/2200), erosion stress, and vegetation stress (mean "
                 "NDVI vs 0.5/0.2).",
        "represents": "Combined environmental pressure on the crop. It is not pest, "
                      "disease, or nutrient stress.",
        "scale": "0-100 · higher is worse",
    },
    {
        "key": "conservation_priority",
        "label": "Conservation Priority Score",
        "short": "Conservation",
        "concern": "direct",
        "build": "Mean of soil-health deficit (100 - soil health), erosion stress, "
                 "water stress, and rotation-diversity deficit (100 - diversity).",
        "represents": "Where conservation practices such as cover crops, buffers, "
                      "and reduced tillage would help most; a relative "
                      "prioritisation.",
        "scale": "0-100 · higher = higher priority",
    },
    {
        "key": "field_variability",
        "label": "Field Variability Rating",
        "short": "Variability",
        "concern": "direct",
        "build": "Mean of map-unit mix (1 - dominant SSURGO map-unit area share), "
                 "clay CV / 0.50, available-water CV / 0.20, and pH SD / 0.70, "
                 "area-weighted from the field's topsoil map units.",
        "represents": "Within-field soil heterogeneity, i.e. how well one field "
                      "average represents the field. Not NDVI or yield variability.",
        "scale": "0-100 · higher = more variable",
    },
]


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rel(path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        return str(path.resolve().relative_to(DATA_ROOT.resolve()))
    except ValueError:
        return str(path)


def _read_csv(path: Path) -> pd.DataFrame | None:
    return pd.read_csv(path) if path.exists() else None


def _num(value) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if np.isfinite(out) else None


def _fmt(value: float | None, digits: int = 0, dash: str = "—") -> str:
    if value is None:
        return dash
    return f"{value:,.{digits}f}"


def _wrap(text: str, width: int = 48) -> str:
    """Greedy word-wrap into Plotly-table ``<br>`` lines."""
    words = str(text).split()
    lines: list[str] = []
    line = ""
    for word in words:
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        lines.append(line)
    return "<br>".join(lines)


def _json_records(frame: pd.DataFrame) -> list[dict]:
    """JSON-safe records (numpy scalars and NaN become Python/None)."""
    if frame is None or frame.empty:
        return []
    out: list[dict] = []
    for rec in frame.to_dict(orient="records"):
        clean: dict = {}
        for key, value in rec.items():
            if value is None:
                clean[key] = None
            elif isinstance(value, np.integer):
                clean[key] = int(value)
            elif isinstance(value, (np.floating, float)):
                clean[key] = None if np.isnan(value) else float(value)
            else:
                clean[key] = value
        out.append(clean)
    return out


def _plotly_bundle() -> str:
    import plotly.offline as po

    return po.get_plotlyjs()


def _fig_div(fig: go.Figure, div_id: str) -> str:
    return pio.to_html(
        fig, full_html=False, include_plotlyjs=False, div_id=div_id,
        config={"displaylogo": False, "responsive": True},
    )


CAPTION_FONT = dict(size=11, color="#5f6f66", style="italic")


def _caption(fig: go.Figure, text: str, *, bottom: int | None = None) -> go.Figure:
    """Stamp a short, muted explanatory caption into the figure's bottom margin.

    The caption is a paper-referenced annotation placed just below the plot area,
    inside the figure, so it travels with the chart into the Dash app as well as
    the static page. ``bottom`` grows the bottom margin to reserve room for the
    caption (plus any x-axis title). The y offset is computed from the figure
    height and margins so it sits in the margin band regardless of figure size.
    This is text-only: it never adds or changes a trace, and it keeps runs
    deterministic (no ids, no timestamps).
    """
    m = fig.layout.margin
    l = m.l if m is not None and m.l is not None else 70
    r = m.r if m is not None and m.r is not None else 30
    t = m.t if m is not None and m.t is not None else 30
    b = bottom if bottom is not None else (m.b if m is not None and m.b is not None else 50)
    fig.update_layout(margin=dict(l=l, r=r, t=t, b=b))
    height = fig.layout.height or 420
    plot_h = max(float(height) - t - b, 1.0)
    y = -((b - 18) / plot_h)  # just below the axes, inside the bottom margin
    fig.add_annotation(
        text=text, xref="paper", yref="paper", x=0.0, y=y,
        xanchor="left", yanchor="middle", showarrow=False, align="left",
        font=CAPTION_FONT,
    )
    return fig


# In-chart captions for the most essential figures: one short takeaway each.
CAPTION_SUST_INDEX = (
    "Headline metric: the mean of the rotation, balance, climate, and soil levers."
    "<br>Every field is scored; the lowest is at the bottom.")
CAPTION_WATER_HEAT = (
    "Dry and hot is upper-left: low rainfall, high heat."
    "<br>These fields pull the climate balance lever down.")
CAPTION_SOIL_MAP = (
    "Greener fill = more sustainable. Hover any field for soil detail;"
    "<br>only the six SSURGO fields carry it.")
CAPTION_SCORECARD = (
    "Yellow is low concern, red is high concern, so all five metrics share"
    "<br>one 0–100 ramp even where higher is worse.")
CAPTION_WEATHER_VAR = (
    "Each dot is one field in one year. A tall column means weather risk"
    "<br>is uneven across the operation that year.")


# --------------------------------------------------------------------------- #
# data loading
# --------------------------------------------------------------------------- #


def _load_fields(eda_dir: Path) -> pd.DataFrame:
    metrics = _read_csv(eda_dir / "field_metrics.csv")
    if metrics is None or metrics.empty:
        raise SystemExit(f"field-eda metrics not found: {eda_dir / 'field_metrics.csv'}")
    for col in ("area_acres", "area_ha", "annual_precip_mean_mm", "seasonal_precip_mean_mm",
                "gdd_seasonal_mean", "cdl_rotation_shannon", "cdl_rotation_distinct",
                "corn_years", "soy_years"):
        if col in metrics.columns:
            metrics[col] = pd.to_numeric(metrics[col], errors="coerce")
    return metrics


def _load_soil() -> pd.DataFrame:
    rows: list[dict] = []
    pattern = "*/farms/*/fields/*/soil/ssurgo_summary.csv"
    for path in sorted(GROWERS_ROOT.glob(pattern)):
        parts = path.parts
        try:
            i = parts.index("growers")
            grower = parts[i + 1]
            j = parts.index("fields")
            field_id = parts[j + 1]
        except (ValueError, IndexError):
            continue
        frame = pd.read_csv(path)
        for _, row in frame.iterrows():
            record = {k: row[k] for k in frame.columns}
            record["grower_slug"] = grower
            record["field_id"] = str(record.get("field_id") or field_id)
            record["_path"] = str(path)
            rows.append(record)
    return pd.DataFrame(rows)


def _load_phenology(pheno_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    metrics = _read_csv(pheno_dir / "field_phenology_metrics.csv")
    series = _read_csv(pheno_dir / "seasonal_series.csv")
    if metrics is None or metrics.empty:
        raise SystemExit(f"phenology metrics not found: {pheno_dir / 'field_phenology_metrics.csv'}")
    return metrics, (series if series is not None else pd.DataFrame())


def _load_weather() -> pd.DataFrame:
    """Per-field daily weather (NASA POWER) for every field that has it."""
    frames: list[pd.DataFrame] = []
    pattern = "*/farms/*/fields/*/weather/daily_weather.csv"
    keep = {"field_id", "date", "T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"}
    for path in sorted(GROWERS_ROOT.glob(pattern)):
        parts = path.parts
        try:
            i = parts.index("growers")
            grower = parts[i + 1]
            j = parts.index("fields")
            field_id = parts[j + 1]
        except (ValueError, IndexError):
            continue
        frame = pd.read_csv(path, usecols=lambda c: c in keep)
        frame["field_id"] = (frame["field_id"].astype(str)
                             if "field_id" in frame.columns else field_id)
        frame["grower_slug"] = grower
        frame["_path"] = str(path)
        frames.append(frame)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _load_boundaries() -> dict[str, dict]:
    """Real field polygons keyed by field_id (GeoJSON, from the CSB boundary step)."""
    out: dict[str, dict] = {}
    pattern = "*/farms/*/fields/*/boundary/field_boundary.geojson"
    for path in sorted(GROWERS_ROOT.glob(pattern)):
        parts = path.parts
        try:
            i = parts.index("growers")
            grower = parts[i + 1]
            j = parts.index("fields")
            field_id = parts[j + 1]
        except (ValueError, IndexError):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for feat in data.get("features", []) or []:
            props = feat.get("properties") or {}
            fid = str(props.get("field_id") or field_id)
            out[fid] = {
                "geometry": feat.get("geometry"),
                "grower": grower,
                "path": str(path),
                "properties": props,
            }
    return out


# --------------------------------------------------------------------------- #
# soil health score
# --------------------------------------------------------------------------- #


def soil_health_score(row: pd.Series) -> dict:
    """Documented heuristic composite of SSURGO summary components (0-100)."""
    om = _num(row.get("avg_om_pct"))
    ph = _num(row.get("avg_ph"))
    cec = _num(row.get("avg_cec"))
    awc = _num(row.get("total_aws_inches"))
    erosion = str(row.get("erosion_risk") or "").strip().lower()

    om_score = None if om is None else min(om / OM_REF_PCT, 1.0) * 100.0
    if ph is None:
        ph_score = None
    else:
        lo, hi = PH_IDEAL
        dev = 0.0 if lo <= ph <= hi else (lo - ph if ph < lo else ph - hi)
        ph_score = max(0.0, 100.0 - dev * PH_PENALTY_PER_UNIT)
    cec_score = None if cec is None else min(cec / CEC_REF, 1.0) * 100.0
    awc_score = None if awc is None else min(awc / AWC_REF_IN, 1.0) * 100.0
    erosion_score = EROSION_SCORE.get(erosion)

    parts = [s for s in (om_score, ph_score, cec_score, awc_score, erosion_score) if s is not None]
    composite = round(float(np.mean(parts)), 1) if parts else None
    return {
        "score": composite,
        "om_score": None if om_score is None else round(om_score, 1),
        "ph_score": None if ph_score is None else round(ph_score, 1),
        "cec_score": None if cec_score is None else round(cec_score, 1),
        "awc_score": None if awc_score is None else round(awc_score, 1),
        "erosion_score": erosion_score,
        "erosion_risk": erosion or None,
        "ph_constraint": str(row.get("ph_constraint") or "").strip() or None,
        "drainage_class": str(row.get("drainage_class") or "").strip() or None,
        "dominant_soil": str(row.get("dominant_soil") or "").strip() or None,
        "avg_om_pct": None if om is None else round(om, 2),
        "avg_ph": None if ph is None else round(ph, 2),
        "avg_cec": None if cec is None else round(cec, 1),
        "total_aws_inches": None if awc is None else round(awc, 2),
    }


# --------------------------------------------------------------------------- #
# KPI computation
# --------------------------------------------------------------------------- #


def _grower_order(fields: pd.DataFrame) -> list[str]:
    return sorted(str(g) for g in fields["grower_slug"].dropna().unique())


def filter_frames_to_grower(frames: dict, grower: str) -> dict:
    """Scope loaded frames to a single grower's fields.

    ``frames`` is the dict returned by the ``_load_*`` helpers (keys: ``fields``,
    ``soil``, ``pheno``, ``series``, ``weather``, ``boundaries``). Every frame is
    filtered to ``grower`` so the figures, KPI cards, and Key findings describe
    only that grower. The input frames are not modified.
    """
    fields = frames["fields"]
    fields = fields[fields["grower_slug"] == grower].reset_index(drop=True)

    def _by_grower(frame: pd.DataFrame, column: str) -> pd.DataFrame:
        if frame.empty or column not in frame.columns:
            return frame
        return frame[frame[column] == grower].reset_index(drop=True)

    boundaries = {fid: b for fid, b in frames["boundaries"].items()
                  if b.get("grower") == grower}
    return {
        "fields": fields,
        "soil": _by_grower(frames["soil"], "grower_slug"),
        "pheno": _by_grower(frames["pheno"], "grower"),
        "series": _by_grower(frames["series"], "grower"),
        "weather": _by_grower(frames["weather"], "grower_slug"),
        "boundaries": boundaries,
    }


def compute_kpis(fields: pd.DataFrame, soil: pd.DataFrame,
                 pheno: pd.DataFrame, series: pd.DataFrame) -> dict:
    growers = _grower_order(fields)
    soil_scored = pd.DataFrame(
        [_soil_row(row) for _, row in soil.iterrows()]
    ) if not soil.empty else pd.DataFrame()

    def _mean(values) -> float | None:
        vals = [v for v in values if v is not None]
        return round(float(np.mean(vals)), 3) if vals else None

    # overall NDVI: mean of scene NDVI; peak: mean peak
    ndvi_scene_mean = _mean(series["ndvi"].tolist()) if not series.empty else None
    ndvi_peak_mean = _mean(pheno["peak_ndvi"].tolist()) if not pheno.empty else None

    rainfall_seasonal = _mean(fields["seasonal_precip_mean_mm"].tolist())
    rainfall_annual = _mean(fields["annual_precip_mean_mm"].tolist())

    soil_mean = _mean(soil_scored["score"].tolist()) if not soil_scored.empty else None
    rotation_mean = _mean(fields["cdl_rotation_shannon"].tolist())

    per_grower: dict[str, dict] = {}
    for grower in growers:
        g_fields = fields[fields["grower_slug"] == grower]
        g_pheno = pheno[pheno["grower"] == grower] if not pheno.empty else pheno
        g_series = series[series["grower"] == grower] if not series.empty else series
        g_soil = soil_scored[soil_scored["grower_slug"] == grower] if not soil_scored.empty else soil_scored

        corn = float(g_fields["corn_years"].sum())
        soy = float(g_fields["soy_years"].sum())
        corn_share = corn / (corn + soy) if (corn + soy) > 0 else None
        balance = None if corn_share is None else 1.0 - abs(corn_share - 0.5) * 2.0

        per_grower[grower] = {
            "fields": int(len(g_fields)),
            "acres": round(float(g_fields["area_acres"].sum()), 1),
            "hectares": round(float(g_fields["area_ha"].sum()), 1),
            "ndvi_scenes_mean": _mean(g_series["ndvi"].tolist()) if not g_series.empty else None,
            "ndvi_peak_mean": _mean(g_pheno["peak_ndvi"].tolist()) if not g_pheno.empty else None,
            "ndvi_fields": int(g_pheno["field_id"].nunique()) if not g_pheno.empty else 0,
            "ndvi_field_years": int(len(g_pheno)),
            "rainfall_seasonal_mm": _mean(g_fields["seasonal_precip_mean_mm"].tolist()),
            "rainfall_annual_mm": _mean(g_fields["annual_precip_mean_mm"].tolist()),
            "gdd_seasonal_mean": _mean(g_fields["gdd_seasonal_mean"].tolist()),
            "soil_fields": int(len(g_soil)),
            "soil_health_mean": _mean(g_soil["score"].tolist()) if not g_soil.empty else None,
            "soil_om_mean": _mean(g_soil["avg_om_pct"].tolist()) if not g_soil.empty else None,
            "soil_ph_mean": _mean(g_soil["avg_ph"].tolist()) if not g_soil.empty else None,
            "rotation_shannon": _mean(g_fields["cdl_rotation_shannon"].tolist()),
            "rotation_distinct": _mean(g_fields["cdl_rotation_distinct"].tolist()),
            "corn_share": None if corn_share is None else round(corn_share, 3),
            "rotation_balance": None if balance is None else round(balance, 3),
        }

    overall = {
        "fields": int(len(fields)),
        "growers": len(growers),
        "acres": round(float(fields["area_acres"].sum()), 1),
        "hectares": round(float(fields["area_ha"].sum()), 1),
        "ndvi_scene_mean": ndvi_scene_mean,
        "ndvi_peak_mean": ndvi_peak_mean,
        "ndvi_fields": int(pheno["field_id"].nunique()) if not pheno.empty else 0,
        "ndvi_field_years": int(len(pheno)),
        "rainfall_seasonal_mm": rainfall_seasonal,
        "rainfall_annual_mm": rainfall_annual,
        "soil_fields": int(len(soil_scored)),
        "soil_health_mean": soil_mean,
        "rotation_shannon_mean": rotation_mean,
    }

    field_scores = []
    if not soil.empty:
        for _, row in soil.iterrows():
            s = _soil_row(row)
            field_scores.append({
                "grower": s["grower_slug"], "field_id": s["field_id"],
                "score": s["score"], "om_score": s["om_score"], "ph_score": s["ph_score"],
                "cec_score": s["cec_score"], "awc_score": s["awc_score"],
                "erosion_score": s["erosion_score"], "dominant_soil": s["dominant_soil"],
            })

    return {
        "growers": growers,
        "overall": overall,
        "per_grower": per_grower,
        "field_soil_scores": field_scores,
        "soil_scored": soil_scored,
        "ndvi_fields": set(pheno["field_id"].astype(str)) if not pheno.empty else set(),
        "soil_fields": set(soil_scored["field_id"].astype(str)) if not soil_scored.empty else set(),
    }


def _soil_row(row: pd.Series) -> dict:
    scored = soil_health_score(row)
    scored["grower_slug"] = row.get("grower_slug")
    scored["field_id"] = str(row.get("field_id"))
    return scored


# --------------------------------------------------------------------------- #
# soil-health metrics (five composites)
# --------------------------------------------------------------------------- #


def _ring_area(ring) -> float:
    """Planar area of a GeoJSON ring (shoelace; schematic, not projected)."""
    if not ring or len(ring) < 3:
        return 0.0
    total = 0.0
    for i in range(len(ring) - 1):
        x1, y1 = float(ring[i][0]), float(ring[i][1])
        x2, y2 = float(ring[i + 1][0]), float(ring[i + 1][1])
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def _geometry_area(geometry) -> float:
    """Planar area of a GeoJSON Polygon/MultiPolygon (holes subtracted)."""
    if not geometry:
        return 0.0
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if gtype == "Polygon":
        return _ring_area(coords[0]) - sum(_ring_area(h) for h in coords[1:])
    if gtype == "MultiPolygon":
        return sum(_ring_area(poly[0]) - sum(_ring_area(h) for h in poly[1:])
                   for poly in coords)
    return 0.0


def _weighted_stats(pairs) -> tuple[float | None, float | None, float | None]:
    """Area-weighted mean, standard deviation, and coefficient of variation."""
    values = [(float(w), float(v)) for w, v in pairs
              if w is not None and v is not None
              and np.isfinite(w) and np.isfinite(v) and w > 0]
    if not values:
        return None, None, None
    total = sum(w for w, _ in values)
    if total <= 0:
        return None, None, None
    mean = sum(w * v for w, v in values) / total
    var = sum(w * (v - mean) ** 2 for w, v in values) / total
    sd = float(np.sqrt(var))
    return mean, sd, (sd / mean if mean else None)


def _soil_variability(soil: pd.DataFrame) -> pd.DataFrame:
    """Within-field soil heterogeneity from SSURGO map units (not NDVI/yield)."""
    if soil is None or soil.empty or "_path" not in soil.columns:
        return pd.DataFrame()
    rows: list[dict] = []
    for _, row in soil.iterrows():
        field_dir = Path(str(row.get("_path"))).parent
        full_path = field_dir / "ssurgo_full.csv"
        geo_path = field_dir / "ssurgo_soil_types.geojson"
        if not full_path.exists() or not geo_path.exists():
            continue
        try:
            full = pd.read_csv(full_path)
            geo = json.loads(geo_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        areas: dict[str, float] = {}
        for feat in geo.get("features", []) or []:
            props = feat.get("properties") or {}
            mukey = str(props.get("mukey") or "").strip()
            if not mukey:
                continue
            areas[mukey] = areas.get(mukey, 0.0) + _geometry_area(feat.get("geometry"))
        total = sum(areas.values())
        if total <= 0 or not areas:
            continue
        shares = {key: value / total for key, value in areas.items()}
        top = full[full["hzdept_r"] == 0].drop_duplicates("mukey").set_index("mukey")
        props = {}
        for mukey, share in shares.items():
            try:
                index = int(float(mukey))
            except (TypeError, ValueError):
                continue
            if index in top.index:
                props[mukey] = (share, top.loc[index])
        clay = _weighted_stats([(s, _num(r.get("claytotal_r")))
                                for s, r in props.values()])
        awc = _weighted_stats([(s, _num(r.get("awc_r")))
                               for s, r in props.values()])
        ph = _weighted_stats([(s, _num(r.get("ph1to1h2o_r")))
                              for s, r in props.values()])
        unit_mix = 1.0 - max(shares.values())
        clay_score = min(max((clay[2] or 0.0) / CLAY_CV_REF, 0.0), 1.0)
        awc_score = min(max((awc[2] or 0.0) / AWC_CV_REF, 0.0), 1.0)
        ph_score = min(max((ph[1] or 0.0) / PH_SD_REF, 0.0), 1.0)
        rows.append({
            "field_id": str(row.get("field_id")),
            "grower_slug": row.get("grower_slug"),
            "n_map_units": int(len(shares)),
            "dominant_share": round(max(shares.values()), 3),
            "unit_mix": round(unit_mix, 3),
            "clay_cv": None if clay[2] is None else round(clay[2], 3),
            "awc_cv": None if awc[2] is None else round(awc[2], 3),
            "ph_sd": None if ph[1] is None else round(ph[1], 3),
            "field_variability": round(
                (unit_mix + clay_score + awc_score + ph_score) / 4.0 * 100.0, 1),
        })
    return pd.DataFrame(rows)


def soil_metric_table(fields: pd.DataFrame, soil: pd.DataFrame,
                      series: pd.DataFrame,
                      variability: pd.DataFrame | None = None) -> pd.DataFrame:
    """Per-field table of the five soil-health metrics (NaN where not computable).

    Soil Health, Conservation Priority, and Field Variability need SSURGO soil;
    Sustainability and Crop Stress are filled for every field from the components
    each one has. The table is the single source for the scorecard, the stress
    breakdown, the conservation/variability panel, and the metrics JSON.
    """
    if fields is None or fields.empty:
        return pd.DataFrame()
    t = fields[["field_id", "grower_slug", "cdl_rotation_shannon",
                "corn_years", "soy_years"]].copy()
    t["field_id"] = t["field_id"].astype(str)
    for col in ("cdl_rotation_shannon", "corn_years", "soy_years"):
        t[col] = pd.to_numeric(t[col], errors="coerce")

    corn = t["corn_years"].fillna(0.0)
    soy = t["soy_years"].fillna(0.0)
    total = corn + soy
    corn_share = (corn / total).where(total > 0)
    diversity = (t["cdl_rotation_shannon"] / SHANNON_MAX).clip(0.0, 1.0)
    balance = (1.0 - (corn_share - 0.5).abs() * 2.0).clip(0.0, 1.0)
    t["rotation_diversity"] = (diversity * 100.0).round(1)
    t["rotation_balance"] = (balance * 100.0).round(1)

    if soil is not None and not soil.empty:
        scored = pd.DataFrame([_soil_row(row) for _, row in soil.iterrows()])
        scored = scored[["field_id", "score", "om_score", "ph_score", "cec_score",
                         "awc_score", "erosion_score", "avg_om_pct", "avg_ph"]]
        scored = scored.rename(columns={"score": "soil_health"})
        scored["field_id"] = scored["field_id"].astype(str)
        t = t.merge(scored, on="field_id", how="left")
    else:
        t["soil_health"] = np.nan

    stress = environmental_stress_table(fields, soil, series)
    stress_cols = ["water_stress", "heat_stress", "erosion_stress",
                   "veg_stress", "stress"]
    if stress is not None and not stress.empty:
        available = [c for c in stress_cols if c in stress.columns]
        st = stress[["field_id", *available]].copy()
        st["field_id"] = st["field_id"].astype(str)
        t = t.merge(st, on="field_id", how="left")
    for col in stress_cols:
        if col not in t.columns:
            t[col] = np.nan

    t["crop_stress"] = t["stress"]
    t["climate_balance"] = (100.0 - t[["water_stress", "heat_stress"]]
                            .mean(axis=1, skipna=True)).round(1)
    t["soil_health_deficit"] = (100.0 - t["soil_health"]).round(1)
    t["diversity_deficit"] = (100.0 - t["rotation_diversity"]).round(1)

    t["sustainability"] = t[["rotation_diversity", "rotation_balance",
                             "climate_balance", "soil_health"]].mean(
        axis=1, skipna=True).round(1)
    t["conservation_priority"] = t[["soil_health_deficit", "erosion_stress",
                                    "water_stress", "diversity_deficit"]].mean(
        axis=1, skipna=True).round(1)
    t.loc[t["soil_health"].isna(), "conservation_priority"] = np.nan

    if variability is None:
        variability = _soil_variability(soil)
    var_cols = ["n_map_units", "dominant_share", "unit_mix", "clay_cv",
                "awc_cv", "ph_sd", "field_variability"]
    if variability is not None and not variability.empty:
        available = [c for c in var_cols if c in variability.columns]
        v = variability[["field_id", *available]].copy()
        v["field_id"] = v["field_id"].astype(str)
        t = t.merge(v, on="field_id", how="left")
    for col in var_cols:
        if col not in t.columns:
            t[col] = np.nan

    t = t.sort_values(["grower_slug", "field_id"]).reset_index(drop=True)
    keep = ["field_id", "grower_slug",
            "soil_health", "sustainability", "crop_stress",
            "conservation_priority", "field_variability",
            "rotation_diversity", "rotation_balance", "climate_balance",
            "water_stress", "heat_stress", "erosion_stress", "veg_stress",
            "soil_health_deficit", "diversity_deficit",
            "om_score", "ph_score", "cec_score", "awc_score", "erosion_score",
            "avg_om_pct", "avg_ph",
            "n_map_units", "dominant_share", "unit_mix",
            "clay_cv", "awc_cv", "ph_sd"]
    return t[[c for c in keep if c in t.columns]]


def soil_metric_coverage(table: pd.DataFrame) -> dict[str, int]:
    """Non-null field count for each of the five soil-health metrics."""
    if table is None or table.empty:
        return {key: 0 for key in SOIL_METRIC_KEYS}
    return {key: int(table[key].notna().sum()) if key in table.columns else 0
            for key in SOIL_METRIC_KEYS}


def soil_metric_means(table: pd.DataFrame) -> dict[str, float | None]:
    """Mean of each soil-health metric across the fields where it is available."""
    if table is None or table.empty:
        return {key: None for key in SOIL_METRIC_KEYS}
    out: dict[str, float | None] = {}
    for key in SOIL_METRIC_KEYS:
        if key in table.columns and table[key].notna().any():
            out[key] = round(float(table[key].mean()), 1)
        else:
            out[key] = None
    return out


def sustainability_summary(table: pd.DataFrame) -> dict:
    """Headline sustainability scorecard numbers shared by both dashboard surfaces.

    Returns the composite index, the four lever means, conservation priority, the
    scored-field coverage, and the per-grower index means. The KPI cards and the
    metrics JSON read from this one dict so the static page and the Dash app show
    identical figures. Soil-derived means cover only the fields with SSURGO soil.
    """
    if table is None or table.empty:
        return {"fields": 0, "scored": 0, "soil_fields": 0, "per_grower": {},
                "sustainability": None, "soil_health": None,
                "rotation_diversity": None, "rotation_balance": None,
                "climate_balance": None, "conservation_priority": None}

    def mean_of(col):
        if col not in table.columns or not table[col].notna().any():
            return None
        return round(float(pd.to_numeric(table[col], errors="coerce").mean()), 1)

    def count_of(col):
        return int(table[col].notna().sum()) if col in table.columns else 0

    per_grower: dict[str, float] = {}
    if "grower_slug" in table.columns and "sustainability" in table.columns:
        slugs = sorted(str(g) for g in table["grower_slug"].dropna().unique())
        for g in slugs:
            sub = pd.to_numeric(
                table.loc[table["grower_slug"].astype(str) == g, "sustainability"],
                errors="coerce").dropna()
            if not sub.empty:
                per_grower[g] = round(float(sub.mean()), 1)

    return {
        "fields": int(len(table)),
        "scored": count_of("sustainability"),
        "soil_fields": count_of("soil_health"),
        "per_grower": per_grower,
        "sustainability": mean_of("sustainability"),
        "soil_health": mean_of("soil_health"),
        "rotation_diversity": mean_of("rotation_diversity"),
        "rotation_balance": mean_of("rotation_balance"),
        "climate_balance": mean_of("climate_balance"),
        "conservation_priority": mean_of("conservation_priority"),
    }


# --------------------------------------------------------------------------- #
# figures
# --------------------------------------------------------------------------- #


def _grower_color(growers: list[str], grower: str) -> str:
    return GROWER_COLORS[growers.index(grower) % len(GROWER_COLORS)]


def _fig_fields_acreage(kpis: dict) -> go.Figure:
    growers = kpis["growers"]
    pg = kpis["per_grower"]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=growers, y=[pg[g]["fields"] for g in growers], name="Fields",
        marker_color=[_grower_color(growers, g) for g in growers],
        text=[pg[g]["fields"] for g in growers], textposition="outside",
    ))
    fig.update_layout(height=380, template="plotly_white",
                      yaxis_title="Fields", showlegend=False,
                      margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _fig_acreage(kpis: dict) -> go.Figure:
    growers = kpis["growers"]
    pg = kpis["per_grower"]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=growers, y=[pg[g]["acres"] for g in growers], name="Acreage (ac)",
        marker_color=[_grower_color(growers, g) for g in growers],
        text=[f"{pg[g]['acres']:,.0f}" for g in growers], textposition="outside",
        hovertemplate="%{x}<br>%{y:,.0f} ac<extra></extra>",
    ))
    fig.update_layout(height=380, template="plotly_white",
                      yaxis_title="Acreage (ac)", showlegend=False,
                      margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _fig_ndvi(kpis: dict) -> go.Figure:
    growers = kpis["growers"]
    pg = kpis["per_grower"]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=growers, y=[pg[g]["ndvi_scenes_mean"] for g in growers], name="Mean NDVI",
        marker_color=[_grower_color(growers, g) for g in growers],
        text=[_fmt(pg[g]["ndvi_scenes_mean"], 3) for g in growers], textposition="outside",
        hovertemplate="%{x}<br>mean NDVI %{y:.3f}<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=growers, y=[pg[g]["ndvi_peak_mean"] for g in growers], name="Mean peak NDVI",
        mode="markers", marker=dict(size=11, symbol="diamond", color="#B5484A",
                                    line=dict(width=0.5, color="white")),
        hovertemplate="%{x}<br>mean peak %{y:.3f}<extra></extra>",
    ))
    fig.update_layout(height=380, template="plotly_white", yaxis_title="NDVI",
                      yaxis_range=[0, 1], legend=dict(orientation="h", y=1.02, x=0),
                      margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _fig_rainfall(kpis: dict) -> go.Figure:
    growers = kpis["growers"]
    pg = kpis["per_grower"]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=growers, y=[pg[g]["rainfall_seasonal_mm"] for g in growers], name="Seasonal (Apr–Sep)",
        marker_color="#4A90D9",
        hovertemplate="%{x}<br>%{y:.0f} mm<extra>Seasonal</extra>",
    ))
    fig.add_trace(go.Bar(
        x=growers, y=[pg[g]["rainfall_annual_mm"] for g in growers], name="Annual",
        marker_color="#9DB8D2",
        hovertemplate="%{x}<br>%{y:.0f} mm<extra>Annual</extra>",
    ))
    fig.update_layout(height=380, template="plotly_white", barmode="group",
                      yaxis_title="Rainfall (mm)", legend=dict(orientation="h", y=1.02, x=0),
                      margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _fig_soil_health_by_field(kpis: dict) -> go.Figure:
    rows = kpis["field_soil_scores"]
    labels = [f"{r['grower']} · {r['field_id']}" for r in rows]
    fig = go.Figure(go.Bar(
        x=labels, y=[r["score"] for r in rows],
        marker_color="#6B8E23",
        text=[_fmt(r["score"], 0) for r in rows], textposition="outside",
        customdata=[[r["dominant_soil"]] for r in rows],
        hovertemplate="%{x}<br>score %{y:.0f}/100<br>%{customdata[0]}<extra></extra>",
    ))
    fig.update_layout(height=380, template="plotly_white", yaxis_range=[0, 100],
                      yaxis_title="Soil health score (/100)",
                      margin=dict(l=60, r=20, t=30, b=90))
    return fig


def _fig_soil_radar(kpis: dict) -> go.Figure:
    soil = kpis.get("soil_scored")
    growers = kpis["growers"]
    axes = ["om_score", "ph_score", "cec_score", "awc_score", "erosion_score"]
    axis_labels = ["Organic matter", "pH", "CEC", "Available water", "Erosion health"]
    fig = go.Figure()
    if soil is not None and not soil.empty:
        for grower in growers:
            sub = soil[soil["grower_slug"] == grower]
            if sub.empty:
                continue
            vals = [round(float(sub[a].mean()), 1) for a in axes]
            fig.add_trace(go.Scatterpolar(
                r=vals + [vals[0]], theta=axis_labels + [axis_labels[0]],
                name=grower, fill="toself", opacity=0.5,
                line=dict(color=_grower_color(growers, grower)),
            ))
    fig.update_layout(
        height=420, template="plotly_white", margin=dict(l=60, r=60, t=40, b=40),
        polar=dict(radialaxis=dict(range=[0, 100], visible=True)),
        legend=dict(orientation="h", y=1.08, x=0),
    )
    return fig


def _fig_sustainability_rotation(kpis: dict) -> go.Figure:
    growers = kpis["growers"]
    pg = kpis["per_grower"]
    # 0-100 display scores from documented reference scales.
    diversity = [None if pg[g]["rotation_shannon"] is None
                 else round(pg[g]["rotation_shannon"] / SHANNON_MAX * 100, 1) for g in growers]
    balance = [None if pg[g]["rotation_balance"] is None
               else round(pg[g]["rotation_balance"] * 100, 1) for g in growers]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=growers, y=diversity, name="Rotation diversity",
                         marker_color="#4E9F3D",
                         hovertemplate="%{x}<br>%{y:.0f}/100<extra>Diversity</extra>"))
    fig.add_trace(go.Bar(x=growers, y=balance, name="Rotation balance (corn–soy)",
                         marker_color="#A3C585",
                         hovertemplate="%{x}<br>%{y:.0f}/100<extra>Balance</extra>"))
    fig.update_layout(height=380, template="plotly_white", barmode="group",
                      yaxis_range=[0, 100], yaxis_title="Score (/100)",
                      legend=dict(orientation="h", y=1.02, x=0),
                      margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _fig_sustainability_soil(kpis: dict) -> go.Figure:
    soil = kpis.get("soil_scored")
    growers = kpis["growers"]
    fig = go.Figure()
    series = [
        ("Organic matter", "om_score", "#E8B33A"),
        ("Erosion health", "erosion_score", "#B07A1E"),
        ("pH health", "ph_score", "#B5484A"),
    ]
    for label, col, color in series:
        y = []
        for grower in growers:
            sub = soil[soil["grower_slug"] == grower] if soil is not None and not soil.empty else None
            y.append(None if sub is None or sub.empty else round(float(sub[col].mean()), 1))
        fig.add_trace(go.Bar(x=growers, y=y, name=label, marker_color=color,
                             hovertemplate="%{x}<br>%{y:.0f}/100<extra>" + label + "</extra>"))
    fig.update_layout(height=380, template="plotly_white", barmode="group",
                      yaxis_range=[0, 100], yaxis_title="Score (/100)",
                      legend=dict(orientation="h", y=1.02, x=0),
                      margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _fig_sustainability_index(table: pd.DataFrame,
                              growers: list[str]) -> go.Figure:
    """Per-field Sustainability Index (/100), highest at top, coloured by grower.

    The index is the mean of the rotation, balance, climate, and soil levers, so
    it is available for every field (the soil lever only where SSURGO exists);
    the hover lists each lever and shows whether soil contributed. This is the
    dashboard's headline sustainability panel.
    """
    fig = go.Figure()
    layout = dict(template="plotly_white",
                  xaxis=dict(range=[0, 100], title="Sustainability Index (/100)"),
                  margin=dict(l=100, r=30, t=30, b=50))
    if table is None or table.empty or "sustainability" not in table.columns:
        fig.update_layout(height=360, **layout)
        return _caption(fig, CAPTION_SUST_INDEX, bottom=78)
    t = table[table["sustainability"].notna()].copy()
    if t.empty:
        fig.update_layout(height=360, **layout)
        return _caption(fig, CAPTION_SUST_INDEX, bottom=78)
    # Highest at top: plot ascending on a horizontal axis, Plotly stacks upward.
    t = t.sort_values(["sustainability", "field_id"])

    def show(col: str) -> list[str]:
        if col not in t.columns:
            return ["—"] * len(t)
        return ["—" if pd.isna(v) else f"{float(v):.0f}" for v in t[col]]

    rd, rb, cb, sh = (show("rotation_diversity"), show("rotation_balance"),
                      show("climate_balance"), show("soil_health"))
    hover = [
        f"<b>{fid}</b><br>index {val:.0f}/100<br>"
        f"rotation diversity {d} · balance {b}<br>"
        f"climate balance {c} · soil health {s}"
        for fid, val, d, b, c, s in zip(
            t["field_id"].astype(str), t["sustainability"], rd, rb, cb, sh)
    ]
    colors = [_grower_color(growers, str(g)) if str(g) in growers else "#9db3a3"
              for g in t["grower_slug"]]
    fig.add_trace(go.Bar(
        x=t["sustainability"], y=t["field_id"].astype(str), orientation="h",
        marker_color=colors, text=[f"{v:.0f}" for v in t["sustainability"]],
        textposition="outside", cliponaxis=False,
        hovertext=hover, hovertemplate="%{hovertext}<extra></extra>",
        showlegend=False))
    # Grower legend via proxy traces, in the shared grower colour order.
    present = set(t["grower_slug"].astype(str))
    for g in growers:
        if g in present:
            fig.add_trace(go.Scatter(
                x=[None], y=[None], mode="markers", name=g,
                marker=dict(color=_grower_color(growers, g), size=10),
                hoverinfo="skip"))
    fig.update_layout(height=max(360, 18 * len(t) + 90), showlegend=True,
                      legend=dict(orientation="h", y=1.02, x=0), **layout)
    return _caption(fig, CAPTION_SUST_INDEX, bottom=78)


def _fig_water_heat(fields: pd.DataFrame, growers: list[str]) -> go.Figure:
    fig = go.Figure()
    for grower in growers:
        sub = fields[fields["grower_slug"] == grower]
        fig.add_trace(go.Scatter(
            x=sub["seasonal_precip_mean_mm"], y=sub["gdd_seasonal_mean"],
            mode="markers", name=grower,
            marker=dict(size=10, color=_grower_color(growers, grower),
                        line=dict(width=0.5, color="white")),
            text=sub["field_id"],
            hovertemplate="<b>%{text}</b><br>%{x:.0f} mm<br>%{y:.0f} °C·d<extra></extra>",
        ))
    fig.update_layout(height=420, template="plotly_white",
                      xaxis_title="Seasonal precip (mm)", yaxis_title="Seasonal GDD (°C·d)",
                      legend=dict(orientation="h", y=1.02, x=0),
                      margin=dict(l=60, r=20, t=30, b=50))
    return _caption(fig, CAPTION_WATER_HEAT, bottom=78)


def _fig_map(fields: pd.DataFrame, growers: list[str],
             soil_fields: set[str], ndvi_fields: set[str]) -> go.Figure:
    fig = go.Figure()
    for grower in growers:
        sub = fields[fields["grower_slug"] == grower]
        coverage = [
            ("soil+NDVI" if (str(f) in soil_fields and str(f) in ndvi_fields)
             else "soil only" if str(f) in soil_fields
             else "NDVI only" if str(f) in ndvi_fields
             else "boundary+weather")
            for f in sub["field_id"]
        ]
        fig.add_trace(go.Scattergeo(
            lon=sub["centroid_lon"], lat=sub["centroid_lat"], mode="markers",
            name=grower,
            marker=dict(size=12, color=_grower_color(growers, grower),
                        line=dict(width=0.5, color="white")),
            text=sub["field_id"],
            customdata=[[cov, float(ac)] for cov, ac in zip(coverage, sub["area_acres"])],
            hovertemplate=("<b>%{text}</b><br>%{customdata[0]}<br>"
                           "%{customdata[1]:,.0f} ac<extra>" + grower + "</extra>"),
        ))
    fig.update_geos(scope="usa", showland=True, landcolor="#eef2ee",
                    showcountries=True, countrycolor="#cccccc",
                    showsubunits=True, subunitcolor="#dddddd")
    fig.update_layout(height=520, template="plotly_white",
                      margin=dict(l=10, r=10, t=10, b=10),
                      legend=dict(orientation="h", y=1.02, x=0))
    return fig


# --------------------------------------------------------------------------- #
# exploratory panels (shared by the static page and the Dash app)
# --------------------------------------------------------------------------- #


def _fig_soil_ph_distribution(kpis: dict) -> go.Figure:
    """Distribution of topsoil pH across the fields that have SSURGO soil data."""
    soil = kpis.get("soil_scored")
    fig = go.Figure()
    if soil is not None and not soil.empty and "avg_ph" in soil.columns:
        ph = soil["avg_ph"].dropna()
        if not ph.empty:
            fig.add_trace(go.Histogram(
                x=ph, nbinsx=8, name="Fields",
                marker_color="#6B8E23", opacity=0.85,
                hovertemplate="pH %{x:.2f}<br>%{y} field(s)<extra></extra>",
            ))
            fig.add_trace(go.Scatter(
                x=ph, y=[0] * len(ph), mode="markers", name="Fields",
                marker=dict(size=12, symbol="line-ns", line=dict(width=2, color="#2E8B57")),
                text=soil.loc[ph.index, "field_id"].astype(str),
                hovertemplate="<b>%{text}</b><br>pH %{x:.2f}<extra></extra>",
            ))
            fig.add_vrect(x0=PH_IDEAL[0], x1=PH_IDEAL[1], fillcolor="#4E9F3D",
                          opacity=0.12, line_width=0,
                          annotation_text="ideal 6.5–7.0", annotation_position="top left")
            fig.add_vline(x=float(ph.mean()), line_dash="dash", line_color="#B5484A",
                          annotation_text=f"mean {ph.mean():.2f}", annotation_position="top right")
    fig.update_layout(height=380, template="plotly_white", bargap=0.05, showlegend=False,
                      xaxis_title="Soil pH (topsoil average)", yaxis_title="Fields",
                      margin=dict(l=60, r=20, t=40, b=50))
    return fig


def _fig_ndvi_by_field(series: pd.DataFrame) -> go.Figure:
    """Per-scene NDVI distribution for each field with downloaded scenes."""
    fig = go.Figure()
    if series is not None and not series.empty and "ndvi" in series.columns:
        growers = sorted(str(g) for g in series["grower"].dropna().unique())
        for field_id in sorted(series["field_id"].astype(str).unique()):
            sub = series[series["field_id"].astype(str) == field_id]
            grower = str(sub["grower"].iloc[0]) if not sub.empty else ""
            color = _grower_color(growers, grower) if grower in growers else "#6B8E23"
            fig.add_trace(go.Box(
                y=sub["ndvi"], name=field_id, boxpoints="all", jitter=0, pointpos=0,
                marker=dict(size=5, color=color), line=dict(color=color),
                fillcolor="rgba(0,0,0,0)", hoveron="points",
                hovertemplate="<b>" + field_id + "</b><br>NDVI %{y:.3f}<extra></extra>",
            ))
    fig.update_layout(height=420, template="plotly_white", showlegend=False,
                      xaxis_title="Field", yaxis_title="NDVI (per scene)",
                      margin=dict(l=60, r=20, t=30, b=50))
    return fig


# --------------------------------------------------------------------------- #
# weather analysis (shared by the static page and the Dash app)
# --------------------------------------------------------------------------- #


def _weather_daily(weather: pd.DataFrame) -> pd.DataFrame:
    """Daily weather with parsed dates, year/month/day-of-year, and mean-method GDD."""
    if weather is None or weather.empty or "date" not in weather.columns:
        return pd.DataFrame()
    w = weather.copy()
    w["date"] = pd.to_datetime(w["date"], errors="coerce")
    w = w.dropna(subset=["date"]).copy()
    w["field_id"] = w["field_id"].astype(str)
    w["year"] = w["date"].dt.year
    w["month"] = w["date"].dt.month
    w["doy"] = w["date"].dt.day_of_year
    if {"T2M_MAX", "T2M_MIN"} <= set(w.columns):
        w["gdd"] = ((w["T2M_MAX"] + w["T2M_MIN"]) / 2.0 - GDD_BASE_C).clip(lower=0.0)
    return w


def weather_seasonal_table(weather: pd.DataFrame) -> pd.DataFrame:
    """Per field-year seasonal (Apr–Sep) rainfall and GDD, plus annual rainfall."""
    w = _weather_daily(weather)
    if w.empty or "PRECTOTCORR" not in w.columns:
        return pd.DataFrame()
    season = w[w["month"].between(WEATHER_SEASON_MONTHS[0], WEATHER_SEASON_MONTHS[1])]
    if season.empty:
        return pd.DataFrame()
    aggs = {"rain": ("PRECTOTCORR", "sum")}
    if "gdd" in season.columns:
        aggs["gdd"] = ("gdd", "sum")
    if "T2M" in season.columns:
        aggs["tmean"] = ("T2M", "mean")
    rows = season.groupby(["field_id", "year"], as_index=False).agg(**aggs)
    annual = (w.groupby(["field_id", "year"], as_index=False)["PRECTOTCORR"]
              .sum().rename(columns={"PRECTOTCORR": "rain_annual"}))
    return rows.merge(annual, on=["field_id", "year"], how="left")


def weather_monthly_climatology(weather: pd.DataFrame) -> pd.DataFrame:
    """Year × month rainfall/temperature and their anomaly vs the record mean."""
    w = _weather_daily(weather)
    if w.empty or "PRECTOTCORR" not in w.columns:
        return pd.DataFrame()
    aggs = {"rain": ("PRECTOTCORR", "sum")}
    if "T2M" in w.columns:
        aggs["tmean"] = ("T2M", "mean")
    per_field = w.groupby(["field_id", "year", "month"], as_index=False).agg(**aggs)
    mean_aggs = {"rain": ("rain", "mean")}
    if "tmean" in per_field.columns:
        mean_aggs["tmean"] = ("tmean", "mean")
    monthly = per_field.groupby(["year", "month"], as_index=False).agg(**mean_aggs)
    if monthly.empty:
        return pd.DataFrame()
    clim_aggs = {"rain_clim": ("rain", "mean")}
    if "tmean" in monthly.columns:
        clim_aggs["tmean_clim"] = ("tmean", "mean")
    clim = monthly.groupby("month", as_index=False).agg(**clim_aggs)
    out = monthly.merge(clim, on="month", how="left")
    out["rain_anomaly"] = out["rain"] - out["rain_clim"]
    if "tmean" in out.columns:
        out["t_anomaly"] = out["tmean"] - out["tmean_clim"]
    for src, dst in (("rain", "rain_z"), ("tmean", "t_z")):
        if src not in out.columns:
            continue
        group = out.groupby("month")[src]
        mean = group.transform("mean")
        std = group.transform("std").replace(0.0, np.nan)
        out[dst] = (out[src] - mean) / std
    return out.sort_values(["year", "month"]).reset_index(drop=True)


def weather_outcome_table(series: pd.DataFrame, seasonal: pd.DataFrame) -> pd.DataFrame:
    """Field-year mean NDVI joined to seasonal rainfall and GDD."""
    if series is None or series.empty or "ndvi" not in series.columns:
        return pd.DataFrame()
    if seasonal is None or seasonal.empty:
        return pd.DataFrame()
    s = series.copy()
    s["field_id"] = s["field_id"].astype(str)
    s["date"] = pd.to_datetime(s["date"], errors="coerce")
    s = s.dropna(subset=["date", "ndvi"])
    if s.empty:
        return pd.DataFrame()
    s["year"] = s["date"].dt.year
    aggs = {"mean_ndvi": ("ndvi", "mean"), "scenes": ("ndvi", "count")}
    if "grower" in s.columns:
        aggs["grower"] = ("grower", "first")
    ndvi = s.groupby(["field_id", "year"], as_index=False).agg(**aggs)
    return seasonal.merge(ndvi, on=["field_id", "year"], how="inner")


# --------------------------------------------------------------------------- #
# key findings (data-derived narrative shared by the static page and the app)
# --------------------------------------------------------------------------- #

_SOIL_CORR_LABELS = {
    "avg_om_pct": "organic matter",
    "avg_ph": "pH",
    "avg_cec": "CEC",
    "total_aws_inches": "available water",
    "avg_clay_pct": "clay",
    "avg_sand_pct": "sand",
}


def _corr_pairs(frame: pd.DataFrame, cols: list[str], top: int = 3) -> list[tuple]:
    """Strongest absolute Pearson pairs among ``cols`` (deterministic order)."""
    present = [c for c in cols if c in frame.columns]
    if len(present) < 2:
        return []
    num = frame[present].apply(pd.to_numeric, errors="coerce")
    if num.dropna(how="all").shape[0] < 3:
        return []
    corr = num.corr()
    pairs: list[tuple] = []
    for i, a in enumerate(present):
        for b in present[i + 1:]:
            r = corr.loc[a, b]
            if pd.notna(r):
                pairs.append((a, b, float(r)))
    pairs.sort(key=lambda p: (-abs(p[2]), p[0], p[1]))
    return pairs[:top]


def key_findings(kpis: dict, soil: pd.DataFrame,
                 soil_metrics: pd.DataFrame,
                 weather: pd.DataFrame) -> list[dict]:
    """Data-derived sustainability narrative for the Key findings section.

    Returns a list of ``{"title", "bullets"}`` sections computed from the same
    frames the panels use, so the prose stays truthful when the data changes.
    The narrative is the dashboard's thesis: the headline Sustainability Index,
    its levers, where to act, climate resilience, the soil foundation, and the
    coverage gaps. Deterministic (sorted iteration, no timestamps) and degrades
    to whatever the data supports, including empty selections in the live app.
    """
    kpis = kpis or {}
    per_grower = kpis.get("per_grower", {}) or {}
    table = soil_metrics if soil_metrics is not None else pd.DataFrame()
    seasonal = weather_seasonal_table(weather) if weather is not None else pd.DataFrame()
    sections: list[dict] = []

    def num(value):
        try:
            out = float(value)
        except (TypeError, ValueError):
            return None
        return out if np.isfinite(out) else None

    def rng(frame, col, digits=1, unit=""):
        if frame is None or frame.empty or col not in frame.columns:
            return None
        vals = pd.to_numeric(frame[col], errors="coerce").dropna()
        if vals.empty:
            return None
        return f"{vals.min():.{digits}f}–{vals.max():.{digits}f}{unit}"

    def mean_of(col, digits=1):
        if table is None or table.empty or col not in table.columns:
            return None
        vals = pd.to_numeric(table[col], errors="coerce").dropna()
        return round(float(vals.mean()), digits) if not vals.empty else None

    def col_values(col):
        if table is None or table.empty or col not in table.columns:
            return pd.Series(dtype=float)
        return pd.to_numeric(table[col], errors="coerce").dropna()

    # 1. the sustainability headline: mean composite, spread, best/worst, per grower
    bullets = []
    sust_mean = mean_of("sustainability")
    if sust_mean is not None:
        vals = col_values("sustainability")
        span = (f" (range {vals.min():.0f}–{vals.max():.0f} across {len(vals)} fields)"
                if not vals.empty else "")
        bullets.append(f"The mean Sustainability Index is {sust_mean:.0f}/100{span} — "
                       f"the composite of the rotation, climate, and soil levers.")
        per = []
        for g in sorted(per_grower):
            if "grower_slug" in table.columns and "sustainability" in table.columns:
                sub = pd.to_numeric(
                    table.loc[table["grower_slug"] == g, "sustainability"],
                    errors="coerce").dropna()
            else:
                sub = pd.Series(dtype=float)
            if not sub.empty:
                per.append(f"{g} {sub.mean():.0f}")
        if per:
            bullets.append("Mean index by grower: " + "; ".join(per) + ".")
        scored = table[table["sustainability"].notna()].sort_values(
            ["sustainability", "field_id"])
        if not scored.empty:
            best, worst = scored.iloc[-1], scored.iloc[0]
            bullets.append(f"Most sustainable: {best['field_id']} "
                           f"({best['sustainability']:.0f}/100); least: {worst['field_id']} "
                           f"({worst['sustainability']:.0f}/100).")
    if bullets:
        sections.append({"title": "The sustainability headline", "bullets": bullets})

    # 2. what drives the index: the four levers and the binding one
    bullets = []
    levers = [("Rotation diversity", "rotation_diversity"),
              ("Rotation balance", "rotation_balance"),
              ("Climate balance", "climate_balance"),
              ("Soil health", "soil_health")]
    present = [(label, mean_of(col)) for label, col in levers]
    present = [(label, value) for label, value in present if value is not None]
    if present:
        bullets.append("Lever means (/100): " + ", ".join(
            f"{label.lower()} {value:.0f}" for label, value in present) + ".")
        label, low = min(present, key=lambda kv: kv[1])
        bullets.append(f"The binding lever is {label.lower()} at {low:.0f}/100 — "
                       f"lifting it raises the composite most.")
    rd = col_values("rotation_diversity")
    if not rd.empty:
        bullets.append(f"Rotation diversity spans {rd.min():.0f}–{rd.max():.0f}/100; "
                       f"the lowest fields carry corn-heavy rotations.")
    if bullets:
        sections.append({"title": "What drives it", "bullets": bullets})

    # 3. where to act: conservation priority, rotation diversification, zoning
    bullets = []
    if not table.empty and "conservation_priority" in table.columns:
        cons = table[table["conservation_priority"].notna()].sort_values(
            ["conservation_priority", "field_id"], ascending=[False, True])
        if not cons.empty:
            top = cons.iloc[0]
            bullets.append(f"Conservation Priority is highest on {top['field_id']} "
                           f"({top['conservation_priority']:.0f}/100): target cover crops, "
                           f"rotation diversification, and reduced tillage there.")
            names = ", ".join(f"{r['field_id']} ({r['conservation_priority']:.0f})"
                              for _, r in cons.head(3).iterrows())
            bullets.append(f"Top intervention targets: {names}.")
    low_rot = table[table["rotation_diversity"].notna()].sort_values(
        ["rotation_diversity", "field_id"]) if "rotation_diversity" in table.columns \
        else pd.DataFrame()
    if not low_rot.empty:
        names = ", ".join(f"{r['field_id']} ({r['rotation_diversity']:.0f})"
                          for _, r in low_rot.head(2).iterrows())
        bullets.append(f"Widen rotations first on {names} — the least diverse fields.")
    if not table.empty and "field_variability" in table.columns:
        hv = table[table["field_variability"].notna()].sort_values(
            ["field_variability", "field_id"], ascending=[False, True])
        if not hv.empty:
            names = ", ".join(f"{r['field_id']} ({r['field_variability']:.0f})"
                              for _, r in hv.head(2).iterrows())
            bullets.append(f"Sample and manage {names} by zone — their within-field "
                           f"variability is highest.")
    if bullets:
        sections.append({"title": "Where to act", "bullets": bullets})

    # 4. climate resilience: the exposure term behind the index
    bullets = []
    cb = mean_of("climate_balance")
    if cb is not None:
        bullets.append(f"Climate balance averages {cb:.0f}/100 "
                       f"(100 − mean water and heat stress).")
    if not seasonal.empty and "year" in seasonal.columns and "rain" in seasonal.columns:
        yr = seasonal.groupby("year")[["rain", "gdd"]].mean()
        if not yr.empty:
            dry, wet, hot = yr["rain"].idxmin(), yr["rain"].idxmax(), yr["gdd"].idxmax()
            bullets.append(
                f"Across 2021–2025 the driest year was {int(dry)} "
                f"({yr.loc[dry, 'rain']:.0f} mm seasonal) and the wettest {int(wet)} "
                f"({yr.loc[wet, 'rain']:.0f} mm); {int(hot)} ran hottest "
                f"({yr.loc[hot, 'gdd']:,.0f} GDD).")
        if seasonal["rain"].notna().sum() > 2 and seasonal["gdd"].notna().sum() > 2:
            r = seasonal["rain"].corr(seasonal["gdd"])
            if pd.notna(r):
                bullets.append(f"Seasonal rainfall and heat move inversely "
                               f"(r = {r:.2f} over {len(seasonal)} field-years): dry years "
                               f"run hot, compounding climate stress.")
    if bullets:
        sections.append({"title": "Climate resilience", "bullets": bullets})

    # 5. soils underpin sustainability: the slowest-moving lever
    bullets = []
    if not table.empty and "soil_health" in table.columns:
        scored = table[table["soil_health"].notna()].sort_values(
            ["soil_health", "field_id"], ascending=[False, True])
        if not scored.empty:
            top = scored.head(3)
            bullets.append("Healthiest soil: " + ", ".join(
                f"{r['field_id']} ({r['soil_health']:.0f})" for _, r in top.iterrows()) + ".")
            worst = scored.iloc[-1]
            bullets.append(
                f"Weakest soil: {worst['field_id']} (soil health {worst['soil_health']:.0f}, "
                f"conservation priority {worst['conservation_priority']:.0f}) — the soil "
                f"lever drags its index down.")
    if soil is not None and not soil.empty:
        pairs = _corr_pairs(soil, list(_SOIL_CORR_LABELS), top=3)
        if pairs:
            text = ", ".join(
                f"{_SOIL_CORR_LABELS[a]}–{_SOIL_CORR_LABELS[b]} r={r:.2f}"
                for a, b, r in pairs)
            bullets.append(f"Soil health tracks organic matter, pH, CEC, and texture "
                           f"({text}; n={len(soil)}, exploratory).")
        ranges = []
        for label, col, digits, unit in (
            ("organic matter", "avg_om_pct", 1, "%"),
            ("pH", "avg_ph", 2, ""),
            ("CEC", "avg_cec", 1, " meq"),
            ("available water", "total_aws_inches", 1, " in"),
        ):
            text = rng(soil, col, digits, unit)
            if text:
                ranges.append(f"{label} {text}")
        if ranges:
            bullets.append("Across the fields with soil, " + ", ".join(ranges) + ".")
    if bullets:
        sections.append({"title": "Soils underpin sustainability", "bullets": bullets})

    # 6. what we don't know: coverage gaps and fixed scope
    bullets = []
    if not table.empty:
        total_fields = int(len(table))
        scored_n = int(table["sustainability"].notna().sum()) \
            if "sustainability" in table.columns else 0
        soil_n = int(table["soil_health"].notna().sum()) \
            if "soil_health" in table.columns else 0
        bullets.append(f"{scored_n} of {total_fields} fields carry a Sustainability Index; "
                       f"the soil lever covers {soil_n} (SSURGO extent).")
        if soil_n == 0:
            bullets.append("Without SSURGO soil the index rests on rotation and climate alone.")
    missing = [g for g in sorted(per_grower)
               if per_grower[g].get("soil_fields") in (0, None)]
    if missing:
        bullets.append("No soil or NDVI data yet for " + ", ".join(missing)
                       + ", so those fields are unscored on the soil lever.")
    if not seasonal.empty and "year" in seasonal.columns:
        yr = seasonal.groupby("year")["rain"].mean()
        if not yr.empty:
            bullets.append(f"Season is fixed to the 2021–2025 window; plan drought "
                           f"contingencies around the {int(yr.idxmin())} pattern "
                           f"({yr.min():.0f} mm seasonal) and watch drainage in the wet years.")
    if bullets:
        sections.append({"title": "What we don't know", "bullets": bullets})

    return sections


def _fig_weather_rainfall(weather: pd.DataFrame) -> go.Figure:
    """Monthly rainfall by year, growing season shaded, with the record monthly mean."""
    fig = go.Figure()
    monthly = pd.DataFrame()
    if weather is not None and not weather.empty and "PRECTOTCORR" in weather.columns:
        w = _weather_daily(weather)
        if not w.empty:
            per_field = w.groupby(["field_id", "year", "month"], as_index=False)[
                "PRECTOTCORR"].sum()
            monthly = per_field.groupby(["year", "month"], as_index=False)[
                "PRECTOTCORR"].mean()
    if not monthly.empty:
        mean_month = monthly.groupby("month")["PRECTOTCORR"].mean()
        for i, year in enumerate(sorted(int(y) for y in monthly["year"].unique())):
            sub = monthly[monthly["year"] == year].sort_values("month")
            customdata = [[MONTH_LABELS[m - 1], float(mean_month.get(m, np.nan))]
                          for m in sub["month"]]
            fig.add_trace(go.Scatter(
                x=sub["month"], y=sub["PRECTOTCORR"], mode="lines+markers",
                name=str(year), line=dict(color=YEAR_COLORS[i % len(YEAR_COLORS)], width=2),
                customdata=customdata,
                hovertemplate=("<b>" + str(year) + "</b> %{customdata[0]}<br>"
                               "%{y:.0f} mm · record mean %{customdata[1]:.0f} mm<extra></extra>"),
            ))
        fig.add_trace(go.Scatter(
            x=list(range(1, 13)), y=[mean_month.get(m, np.nan) for m in range(1, 13)],
            mode="lines", name="Record mean",
            line=dict(color="#666666", width=1.5, dash="dash"),
            customdata=MONTH_LABELS,
            hovertemplate="%{customdata} record mean %{y:.0f} mm<extra></extra>",
        ))
    fig.add_vrect(x0=WEATHER_SEASON_MONTHS[0] - 0.5, x1=WEATHER_SEASON_MONTHS[1] + 0.5,
                  fillcolor="#7bc96f", opacity=0.08, line_width=0, layer="below")
    fig.update_layout(height=400, template="plotly_white",
                      xaxis=dict(title="Month", tickmode="array",
                                 tickvals=list(range(1, 13)), ticktext=MONTH_LABELS),
                      yaxis_title="Monthly rainfall (mm)",
                      legend=dict(orientation="h", y=1.02, x=0),
                      margin=dict(l=60, r=20, t=30, b=50))
    return fig


def _fig_weather_anomalies(weather: pd.DataFrame) -> go.Figure:
    """Year × month precipitation and temperature anomalies vs the record mean."""
    fig = make_subplots(
        rows=1, cols=2,
        subplot_titles=("Precipitation anomaly (mm)", "Temperature anomaly (°C)"),
        horizontal_spacing=0.18,
    )
    clim = weather_monthly_climatology(weather)
    if not clim.empty:
        years = sorted(int(y) for y in clim["year"].unique())
        months = list(range(1, 13))

        def _grid(value_col: str, z_col: str) -> tuple[list, list]:
            z, zs = [], []
            for year in years:
                row_z, row_s = [], []
                for month in months:
                    hit = clim[(clim["year"] == year) & (clim["month"] == month)]
                    if hit.empty:
                        row_z.append(np.nan)
                        row_s.append(np.nan)
                    else:
                        row_z.append(float(hit[value_col].iloc[0]))
                        row_s.append(float(hit[z_col].iloc[0])
                                     if z_col in hit.columns else np.nan)
                z.append(row_z)
                zs.append(row_s)
            return z, zs

        rain_anom, rain_z = _grid("rain_anomaly", "rain_z")
        fig.add_trace(go.Heatmap(
            z=rain_anom, x=MONTH_LABELS, y=[str(y) for y in years],
            customdata=rain_z, colorscale=ANOMALY_PRECIP_SCALE, zmid=0,
            xgap=1, ygap=1,
            colorbar=dict(title="mm", len=0.72, x=0.44, xanchor="left"),
            hovertemplate=("%{y} %{x}<br>rain anomaly %{z:.0f} mm "
                           "(z %{customdata:.2f})<extra></extra>"),
        ), row=1, col=1)
        if "t_anomaly" in clim.columns:
            temp_anom, temp_z = _grid("t_anomaly", "t_z")
            fig.add_trace(go.Heatmap(
                z=temp_anom, x=MONTH_LABELS, y=[str(y) for y in years],
                customdata=temp_z, colorscale=ANOMALY_TEMP_SCALE, zmid=0,
                xgap=1, ygap=1,
                colorbar=dict(title="°C", len=0.72, x=1.02, xanchor="left"),
                hovertemplate=("%{y} %{x}<br>temp anomaly %{z:.1f} °C "
                               "(z %{customdata:.2f})<extra></extra>"),
            ), row=1, col=2)
    fig.update_layout(height=400, template="plotly_white",
                      margin=dict(l=60, r=100, t=60, b=50))
    fig.update_yaxes(autorange="reversed")
    return fig


def _fig_weather_temp_gdd(weather: pd.DataFrame) -> go.Figure:
    """Monthly temperature range and cumulative growing degree days by year."""
    fig = make_subplots(
        rows=1, cols=2,
        subplot_titles=("Monthly temperature (°C)", "Cumulative GDD (base 10 °C)"),
        horizontal_spacing=0.10,
    )
    w = _weather_daily(weather)
    if not w.empty and "T2M" in w.columns:
        aggs = {"t": ("T2M", "mean")}
        if "T2M_MIN" in w.columns:
            aggs["tmin"] = ("T2M_MIN", "mean")
        if "T2M_MAX" in w.columns:
            aggs["tmax"] = ("T2M_MAX", "mean")
        monthly = w.groupby("month", as_index=False).agg(**aggs).sort_values("month")
        if {"tmin", "tmax"} <= set(monthly.columns):
            band_x = list(monthly["month"]) + list(monthly["month"])[::-1]
            band_y = list(monthly["tmax"]) + list(monthly["tmin"])[::-1]
            fig.add_trace(go.Scatter(
                x=band_x, y=band_y, fill="toself", mode="lines",
                line=dict(width=0), fillcolor="rgba(176,122,30,0.18)",
                hoverinfo="skip", showlegend=False), row=1, col=1)
        fig.add_trace(go.Scatter(
            x=monthly["month"], y=monthly["t"], mode="lines+markers", name="Mean T",
            line=dict(color="#B07A1E", width=2),
            customdata=[MONTH_LABELS[m - 1] for m in monthly["month"]],
            hovertemplate="%{customdata}: %{y:.1f} °C<extra></extra>"), row=1, col=1)

    if "gdd" in w.columns:
        season = w[w["month"].between(WEATHER_SEASON_MONTHS[0],
                                      WEATHER_SEASON_MONTHS[1])].copy()
        if not season.empty:
            season = season.sort_values(["field_id", "year", "date"])
            season["season_day"] = season.groupby(["field_id", "year"]).cumcount() + 1
            season["cum_gdd"] = season.groupby(["field_id", "year"])["gdd"].cumsum()
            curves = season.groupby(["year", "season_day"], as_index=False)[
                "cum_gdd"].mean()
            ref = pd.Timestamp("2023-04-01")
            curves["md"] = (ref + pd.to_timedelta(curves["season_day"] - 1, unit="D")
                            ).dt.strftime("%b %d")
            finals = []
            for i, year in enumerate(sorted(int(y) for y in curves["year"].unique())):
                sub = curves[curves["year"] == year].sort_values("season_day")
                if sub.empty:
                    continue
                finals.append(float(sub["cum_gdd"].iloc[-1]))
                fig.add_trace(go.Scatter(
                    x=sub["season_day"], y=sub["cum_gdd"], mode="lines", name=str(year),
                    line=dict(color=YEAR_COLORS[i % len(YEAR_COLORS)], width=2),
                    customdata=sub["md"],
                    hovertemplate=("<b>" + str(year) + "</b> %{customdata}<br>"
                                   "cumulative %{y:.0f} °C·d<extra></extra>"),
                ), row=1, col=2)
            if finals:
                mean_final = float(np.mean(finals))
                fig.add_hline(
                    y=mean_final, line=dict(color="#666666", width=1.2, dash="dash"),
                    annotation_text=f"season mean {mean_final:.0f}",
                    annotation_position="bottom right", row=1, col=2)
            tickvals = [1, 31, 62, 92, 123, 154, 184]
            fig.update_xaxes(tickmode="array", tickvals=tickvals,
                             ticktext=["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct"],
                             row=1, col=2)

    fig.update_xaxes(tickmode="array", tickvals=list(range(1, 13)),
                     ticktext=MONTH_LABELS, row=1, col=1)
    fig.update_yaxes(title_text="°C", row=1, col=1)
    fig.update_yaxes(title_text="Cumulative GDD", row=1, col=2)
    fig.update_xaxes(title_text="Month", row=1, col=1)
    fig.update_xaxes(title_text="Growing season", row=1, col=2)
    fig.update_layout(height=420, template="plotly_white",
                      legend=dict(orientation="h", y=1.12, x=1.0, xanchor="right"),
                      margin=dict(l=60, r=20, t=60, b=50))
    return fig


def _fig_weather_variability(seasonal: pd.DataFrame) -> go.Figure:
    """Field-year seasonal rainfall and GDD distributions by year."""
    fig = make_subplots(
        rows=1, cols=2,
        subplot_titles=("Seasonal rainfall (mm)", "Seasonal GDD (°C·d)"),
        horizontal_spacing=0.10,
    )
    if seasonal is not None and not seasonal.empty:
        for i, year in enumerate(sorted(int(y) for y in seasonal["year"].unique())):
            sub = seasonal[seasonal["year"] == year]
            color = YEAR_COLORS[i % len(YEAR_COLORS)]
            fig.add_trace(go.Box(
                y=sub["rain"], name=str(year), marker_color=color, line_color=color,
                boxpoints="all", jitter=0.45, pointpos=0,
                marker=dict(size=4, opacity=0.7),
                hovertemplate=("<b>" + str(year) + "</b><br>%{y:.0f} mm<extra></extra>"),
                showlegend=False), row=1, col=1)
            if "gdd" in sub.columns:
                fig.add_trace(go.Box(
                    y=sub["gdd"], name=str(year), marker_color=color, line_color=color,
                    boxpoints="all", jitter=0.45, pointpos=0,
                    marker=dict(size=4, opacity=0.7),
                    hovertemplate=("<b>" + str(year) + "</b><br>%{y:.0f} °C·d<extra></extra>"),
                    showlegend=False), row=1, col=2)
    fig.update_yaxes(title_text="Seasonal rainfall (mm)", row=1, col=1)
    fig.update_yaxes(title_text="Seasonal GDD (°C·d)", row=1, col=2)
    fig.update_xaxes(title_text="Year", row=1, col=1)
    fig.update_xaxes(title_text="Year", row=1, col=2)
    fig.update_layout(height=420, template="plotly_white", showlegend=False,
                      margin=dict(l=60, r=20, t=50, b=50))
    return _caption(fig, CAPTION_WEATHER_VAR, bottom=80)


def _fig_weather_outcome(outcome: pd.DataFrame) -> go.Figure:
    """Mean NDVI against seasonal rainfall and GDD (field-years; exploratory)."""
    fig = make_subplots(
        rows=1, cols=2,
        subplot_titles=("NDVI vs seasonal rainfall", "NDVI vs seasonal GDD"),
        horizontal_spacing=0.10,
    )
    if outcome is not None and not outcome.empty and "mean_ndvi" in outcome.columns:
        growers = (sorted(str(g) for g in outcome["grower"].dropna().unique())
                   if "grower" in outcome.columns else [])
        colors = {g: GROWER_COLORS[i % len(GROWER_COLORS)]
                  for i, g in enumerate(growers)}
        for xcol, unit, col in (("rain", "mm", 1), ("gdd", "°C·d", 2)):
            if xcol not in outcome.columns:
                continue
            sub = outcome.dropna(subset=[xcol, "mean_ndvi"])
            if sub.empty:
                continue
            if growers:
                for grower in growers:
                    s = sub[sub["grower"] == grower]
                    if s.empty:
                        continue
                    customdata = [[str(r["field_id"]), int(r["year"]),
                                   float(r[xcol]), float(r["mean_ndvi"])]
                                  for _, r in s.iterrows()]
                    fig.add_trace(go.Scatter(
                        x=s[xcol], y=s["mean_ndvi"], mode="markers", name=grower,
                        marker=dict(size=9, color=colors[grower],
                                    line=dict(width=0.5, color="white")),
                        customdata=customdata,
                        hovertemplate=("<b>%{customdata[0]}</b> %{customdata[1]}<br>"
                                       "%{customdata[2]:.0f} " + unit +
                                       " · NDVI %{customdata[3]:.3f}<extra></extra>"),
                        showlegend=(col == 1)), row=1, col=col)
            else:
                fig.add_trace(go.Scatter(
                    x=sub[xcol], y=sub["mean_ndvi"], mode="markers",
                    showlegend=False), row=1, col=col)
            x = sub[xcol].astype(float).to_numpy()
            y = sub["mean_ndvi"].astype(float).to_numpy()
            if len(x) >= 2 and float(x.max() - x.min()) > 0:
                slope, intercept = np.polyfit(x, y, 1)
                xs = np.linspace(x.min(), x.max(), 50)
                fig.add_trace(go.Scatter(
                    x=xs, y=slope * xs + intercept, mode="lines",
                    line=dict(color="#444444", width=1.5, dash="dash"),
                    hoverinfo="skip", showlegend=False), row=1, col=col)
                r = float(np.corrcoef(x, y)[0, 1])
                fig.add_annotation(
                    x=0.03, y=0.97,
                    xref="x domain" if col == 1 else "x2 domain",
                    yref="y domain" if col == 1 else "y2 domain",
                    text=f"r = {r:+.2f} · n = {len(x)}", showarrow=False,
                    align="left", font=dict(size=11, color="#333333"))
    fig.update_xaxes(title_text="Seasonal rainfall (mm)", row=1, col=1)
    fig.update_xaxes(title_text="Seasonal GDD (°C·d)", row=1, col=2)
    fig.update_yaxes(title_text="Mean NDVI", row=1, col=1)
    fig.update_yaxes(title_text="Mean NDVI", row=1, col=2)
    fig.update_layout(height=420, template="plotly_white",
                      legend=dict(orientation="h", y=1.12, x=0),
                      margin=dict(l=60, r=20, t=60, b=50))
    return fig


def env_correlation_table(fields: pd.DataFrame, soil: pd.DataFrame,
                          pheno: pd.DataFrame, series: pd.DataFrame) -> pd.DataFrame:
    """Complete-case field-level table of environmental variables for correlation."""
    if fields is None or fields.empty:
        return pd.DataFrame()
    base = fields[["field_id", "seasonal_precip_mean_mm", "annual_precip_mean_mm",
                   "gdd_seasonal_mean", "cdl_rotation_shannon"]].copy()
    base["field_id"] = base["field_id"].astype(str)
    if soil is not None and not soil.empty:
        scols = [c for c in ("avg_om_pct", "avg_ph", "avg_cec", "total_aws_inches",
                             "avg_clay_pct", "avg_sand_pct") if c in soil.columns]
        s = soil[["field_id", *scols]].copy()
        s["field_id"] = s["field_id"].astype(str)
        base = base.merge(s, on="field_id", how="inner")
    if pheno is not None and not pheno.empty:
        peak = pheno.groupby("field_id")["peak_ndvi"].mean().rename("peak_ndvi").reset_index()
        peak["field_id"] = peak["field_id"].astype(str)
        base = base.merge(peak, on="field_id", how="inner")
    if series is not None and not series.empty:
        mv = series.groupby("field_id")["ndvi"].mean().rename("mean_ndvi").reset_index()
        mv["field_id"] = mv["field_id"].astype(str)
        base = base.merge(mv, on="field_id", how="inner")
    value_cols = [c for c in base.columns if c != "field_id"]
    base[value_cols] = base[value_cols].apply(pd.to_numeric, errors="coerce")
    return base.dropna(subset=value_cols)


def _fig_env_correlation(fields: pd.DataFrame, soil: pd.DataFrame,
                         pheno: pd.DataFrame, series: pd.DataFrame) -> go.Figure:
    """Pearson correlation heatmap among field environmental variables."""
    table = env_correlation_table(fields, soil, pheno, series)
    fig = go.Figure()
    n = int(len(table))
    if n >= 2:
        num = table.drop(columns=["field_id"])
        corr = num.corr()
        labels = [ENV_CORR_LABELS.get(c, c) for c in corr.columns]
        fig.add_trace(go.Heatmap(
            z=corr.values, x=labels, y=labels, zmin=-1, zmax=1,
            colorscale="RdBu", reversescale=True,
            text=[[f"{v:.2f}" for v in row] for row in corr.values],
            texttemplate="%{text}",
            hovertemplate="%{y} vs %{x}<br>r = %{z:.2f}<extra></extra>",
            colorbar=dict(title="r"),
        ))
    fig.update_layout(height=560, template="plotly_white",
                      title=dict(text=f"Pearson r · n={n} fields", font=dict(size=12)),
                      xaxis=dict(tickangle=-40), yaxis=dict(autorange="reversed"),
                      margin=dict(l=150, r=20, t=50, b=120))
    return fig


def field_ranking_table(fields: pd.DataFrame, soil_scored: pd.DataFrame,
                        series: pd.DataFrame, metric: str = "rainfall_seasonal"):
    """(table, axis-title) ranking fields by the chosen metric, ascending."""
    if metric == "acreage":
        if fields is None or fields.empty:
            return pd.DataFrame(), "Acreage (ac)"
        t = fields[["field_id", "grower_slug", "area_acres"]].copy()
        t = t.rename(columns={"area_acres": "value", "grower_slug": "grower"})
        title = "Acreage (ac)"
    elif metric == "ndvi":
        if series is None or series.empty:
            return pd.DataFrame(), "Mean NDVI"
        t = series.groupby("field_id").agg(
            value=("ndvi", "mean"), grower=("grower", "first")).reset_index()
        title = "Mean NDVI"
    elif metric == "soil_health":
        if soil_scored is None or soil_scored.empty:
            return pd.DataFrame(), "Soil health score (/100)"
        t = soil_scored[["field_id", "grower_slug", "score"]].copy()
        t = t.rename(columns={"score": "value", "grower_slug": "grower"})
        title = "Soil health score (/100)"
    else:  # rainfall_seasonal
        if fields is None or fields.empty:
            return pd.DataFrame(), "Seasonal rainfall (mm)"
        t = fields[["field_id", "grower_slug", "seasonal_precip_mean_mm"]].copy()
        t = t.rename(columns={"seasonal_precip_mean_mm": "value", "grower_slug": "grower"})
        title = "Seasonal rainfall (mm)"

    if "grower" not in t.columns:
        t = t.rename(columns={"grower_slug": "grower"})
    t["field_id"] = t["field_id"].astype(str)
    t["value"] = pd.to_numeric(t["value"], errors="coerce")
    t = t.dropna(subset=["value"]).sort_values("value", ascending=True)
    return t, title


def _fig_field_ranking(fields: pd.DataFrame, soil_scored: pd.DataFrame,
                       series: pd.DataFrame, metric: str = "rainfall_seasonal") -> go.Figure:
    """Fields ranked by a metric (largest at top)."""
    t, title = field_ranking_table(fields, soil_scored, series, metric)
    digits = 3 if metric == "ndvi" else 0 if metric == "acreage" else 1
    fig = go.Figure()
    if t is not None and not t.empty:
        growers = sorted(str(g) for g in t["grower"].dropna().unique())
        fig.add_trace(go.Bar(
            x=t["value"], y=t["field_id"], orientation="h",
            marker_color=[_grower_color(growers, str(g)) for g in t["grower"]],
            text=[_fmt(v, digits) for v in t["value"]], textposition="outside",
            customdata=[[str(g)] for g in t["grower"]],
            hovertemplate="<b>%{y}</b><br>" + title + " %{x:,.1f}<br>%{customdata[0]}<extra></extra>",
        ))
    height = min(max(380, 20 * max(1, 0 if t is None else len(t)) + 120), 900)
    fig.update_layout(height=height, template="plotly_white", showlegend=False,
                      xaxis_title=title, yaxis_title="Field",
                      margin=dict(l=70, r=30, t=30, b=50))
    return fig


# --------------------------------------------------------------------------- #
# soil-health section (shared by the static page and the Dash app)
# --------------------------------------------------------------------------- #


def _scorecard_hover(row: pd.Series, key: str) -> str:
    """Component breakdown shown when hovering a scorecard cell."""
    def f(value, digits: int = 0) -> str:
        if value is None or pd.isna(value):
            return "—"
        return f"{float(value):.{digits}f}"

    if key == "soil_health":
        return (f"score {f(row.get('soil_health'))}<br>"
                f"OM {f(row.get('avg_om_pct'), 1)}% ({f(row.get('om_score'))}) · "
                f"pH {f(row.get('avg_ph'), 2)} ({f(row.get('ph_score'))})<br>"
                f"CEC ({f(row.get('cec_score'))}) · AWC ({f(row.get('awc_score'))}) · "
                f"erosion ({f(row.get('erosion_score'))})")
    if key == "sustainability":
        return (f"index {f(row.get('sustainability'), 1)}<br>"
                f"diversity {f(row.get('rotation_diversity'))} · "
                f"balance {f(row.get('rotation_balance'))} · "
                f"climate {f(row.get('climate_balance'))} · "
                f"soil {f(row.get('soil_health'))}")
    if key == "crop_stress":
        return (f"indicator {f(row.get('crop_stress'), 1)}<br>"
                f"water {f(row.get('water_stress'))} · heat {f(row.get('heat_stress'))} · "
                f"erosion {f(row.get('erosion_stress'))} · veg {f(row.get('veg_stress'))}")
    if key == "conservation_priority":
        return (f"priority {f(row.get('conservation_priority'), 1)}<br>"
                f"soil deficit {f(row.get('soil_health_deficit'))} · "
                f"erosion {f(row.get('erosion_stress'))} · "
                f"water {f(row.get('water_stress'))} · "
                f"diversity deficit {f(row.get('diversity_deficit'))}")
    if key == "field_variability":
        share = row.get("dominant_share")
        share_pct = ("—" if share is None or pd.isna(share)
                     else f"{float(share) * 100:.0f}")
        return (f"rating {f(row.get('field_variability'), 1)}<br>"
                f"{f(row.get('n_map_units'))} map units · dominant {share_pct}%<br>"
                f"clay CV {f(row.get('clay_cv'), 2)} · "
                f"AWC CV {f(row.get('awc_cv'), 2)} · pH SD {f(row.get('ph_sd'), 2)}")
    return ""


def _fig_soil_metric_definitions(table: pd.DataFrame) -> go.Figure:
    """Table: how each soil-health metric is built and what it represents."""
    coverage = soil_metric_coverage(table)
    rows = []
    for spec in SOIL_METRIC_DEFS:
        rows.append([
            f"<b>{spec['label']}</b>",
            _wrap(spec["build"], 54),
            _wrap(spec["represents"], 48),
            spec["scale"],
            f"{coverage.get(spec['key'], 0)} fields",
        ])
    fig = go.Figure(go.Table(
        header=dict(
            values=["<b>Metric</b>", "<b>How it is built</b>",
                    "<b>What it represents</b>", "<b>Scale &amp; direction</b>",
                    "<b>Coverage</b>"],
            fill_color="#eef2ee", align="left",
            font=dict(size=12, color="#243026")),
        cells=dict(
            values=[list(col) for col in zip(*rows)],
            fill_color="white", align="left",
            font=dict(size=11, color="#243026"), height=74),
        columnwidth=[105, 320, 300, 100, 75],
    ))
    fig.update_layout(height=440, template="plotly_white",
                      margin=dict(l=10, r=10, t=10, b=10))
    return fig


def _fig_soil_scorecard(table: pd.DataFrame) -> go.Figure:
    """Direction-aware five-metric heatmap for the fields with soil data."""
    fig = go.Figure()
    if table is not None and not table.empty and "soil_health" in table.columns:
        sub = table[table["soil_health"].notna()].copy()
        if not sub.empty:
            labels = [f"{r['grower_slug']} · {r['field_id']}"
                      for _, r in sub.iterrows()]
            z, text, custom = [], [], []
            for _, r in sub.iterrows():
                zrow, trow, crow = [], [], []
                for spec in SOIL_METRIC_DEFS:
                    value = r.get(spec["key"])
                    if value is None or pd.isna(value):
                        zrow.append(None)
                        trow.append("—")
                        crow.append("no data")
                        continue
                    value = float(value)
                    concern = 100.0 - value if spec["concern"] == "invert" else value
                    zrow.append(round(concern, 1))
                    trow.append(f"{value:.0f}")
                    crow.append(_scorecard_hover(r, spec["key"]))
                z.append(zrow)
                text.append(trow)
                custom.append(crow)
            fig.add_trace(go.Heatmap(
                z=z,
                x=[spec["short"] for spec in SOIL_METRIC_DEFS],
                y=labels,
                colorscale=SOIL_CONCERN_SCALE, zmin=0, zmax=100,
                text=text, texttemplate="%{text}",
                customdata=custom, xgap=2, ygap=2,
                colorbar=dict(title="Concern<br>(0 best)", len=0.85),
                hovertemplate="<b>%{y}</b> · %{x}<br>%{customdata}<extra></extra>",
            ))
    fig.update_layout(height=420, template="plotly_white",
                      xaxis=dict(side="top"),
                      margin=dict(l=150, r=30, t=60, b=30))
    return _caption(fig, CAPTION_SCORECARD, bottom=56)


def _fig_soil_stress_breakdown(table: pd.DataFrame) -> go.Figure:
    """Stacked contributions (each a quarter of the mean) to Crop Stress."""
    fig = go.Figure()
    if table is not None and not table.empty and "crop_stress" in table.columns:
        sub = table[table["soil_health"].notna()].copy()
        sub = sub.sort_values("crop_stress", ascending=True)
        if not sub.empty:
            labels = [str(r["field_id"]) for _, r in sub.iterrows()]
            series = [
                ("Water", "water_stress", "#4E79A7"),
                ("Heat", "heat_stress", "#E15759"),
                ("Erosion", "erosion_stress", "#B07A1E"),
                ("Vegetation", "veg_stress", "#59A14F"),
            ]
            for label, col, color in series:
                fig.add_trace(go.Bar(
                    x=labels, y=(sub[col] / 4.0).fillna(0.0), name=label,
                    marker_color=color,
                    customdata=[[str(g),
                                 None if pd.isna(v) else float(v)]
                                for g, v in zip(sub["grower_slug"], sub[col])],
                    hovertemplate=("<b>%{x}</b> · %{customdata[0]}<br>"
                                   + label + " %{customdata[1]:.0f}/100<br>"
                                   "adds %{y:.1f} to the mean<extra></extra>"),
                ))
            fig.add_trace(go.Scatter(
                x=labels, y=sub["crop_stress"], mode="markers",
                name="Indicator (mean)",
                customdata=[[str(g)] for g in sub["grower_slug"]],
                marker=dict(symbol="diamond", size=12, color="#111111",
                            line=dict(width=1, color="white")),
                hovertemplate=("<b>%{x}</b> · %{customdata[0]}<br>"
                               "Crop Stress Indicator %{y:.1f}<extra></extra>"),
            ))
    fig.update_layout(height=420, template="plotly_white", barmode="stack",
                      yaxis=dict(title="Contribution to Crop Stress (/100)",
                                 range=[0, 100]),
                      legend=dict(orientation="h", y=1.02, x=0),
                      margin=dict(l=60, r=20, t=40, b=70))
    return fig


def _fig_soil_conservation_variability(table: pd.DataFrame) -> go.Figure:
    """Ranked Conservation Priority and Field Variability for the soil fields."""
    fig = make_subplots(
        rows=1, cols=2,
        subplot_titles=("Conservation Priority Score", "Field Variability Rating"),
        horizontal_spacing=0.16,
    )
    if table is not None and not table.empty and "soil_health" in table.columns:
        sub = table[table["soil_health"].notna()].copy()
        if not sub.empty:
            growers = sorted(str(g) for g in sub["grower_slug"].dropna().unique())
            cons = sub.sort_values("conservation_priority", ascending=True)
            fig.add_trace(go.Bar(
                x=cons["conservation_priority"], y=cons["field_id"], orientation="h",
                marker_color=[_grower_color(growers, str(g))
                              for g in cons["grower_slug"]],
                text=[_fmt(v, 0) for v in cons["conservation_priority"]],
                textposition="outside",
                customdata=[[str(g)] for g in cons["grower_slug"]],
                hovertemplate=("<b>%{y}</b> · %{customdata[0]}<br>"
                               "priority %{x:.0f}/100<extra></extra>"),
            ), row=1, col=1)

            var = sub.sort_values("field_variability", ascending=True)
            var_custom = []
            for _, r in var.iterrows():
                share = r.get("dominant_share")
                var_custom.append([
                    str(r.get("grower_slug")),
                    _fmt(r.get("n_map_units"), 0),
                    "—" if share is None or pd.isna(share)
                    else f"{float(share) * 100:.0f}",
                    _fmt(r.get("clay_cv"), 2),
                    _fmt(r.get("awc_cv"), 2),
                    _fmt(r.get("ph_sd"), 2),
                ])
            fig.add_trace(go.Bar(
                x=var["field_variability"], y=var["field_id"], orientation="h",
                marker_color="#7A4E9E",
                text=[_fmt(v, 0) for v in var["field_variability"]],
                textposition="outside",
                customdata=var_custom,
                hovertemplate=("<b>%{y}</b> · %{customdata[0]}<br>"
                               "rating %{x:.0f}/100<br>"
                               "%{customdata[1]} map units · dominant %{customdata[2]}%<br>"
                               "clay CV %{customdata[3]} · AWC CV %{customdata[4]} · "
                               "pH SD %{customdata[5]}<extra></extra>"),
            ), row=1, col=2)

            fig.update_xaxes(range=[0, 100], title_text="Score (/100)", row=1, col=1)
            fig.update_xaxes(range=[0, 100], title_text="Score (/100)", row=1, col=2)
    fig.update_layout(height=430, template="plotly_white", showlegend=False,
                      margin=dict(l=70, r=40, t=60, b=50))
    return fig


# --------------------------------------------------------------------------- #
# geospatial panels (shared by the static page and the Dash app)
# --------------------------------------------------------------------------- #


def _polygon_rings(geometry: dict | None) -> list[list]:
    """Return every ring of a GeoJSON Polygon/MultiPolygon (outer + holes)."""
    if not geometry:
        return []
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if gtype == "Polygon":
        return list(coords)
    if gtype == "MultiPolygon":
        rings: list[list] = []
        for poly in coords:
            rings.extend(poly)
        return rings
    return []


def _feature_collection(boundaries: dict[str, dict], field_ids) -> dict:
    """GeoJSON FeatureCollection (id=field_id) for the requested fields."""
    features = []
    for fid in field_ids:
        fid = str(fid)
        boundary = boundaries.get(fid)
        if not boundary or not boundary.get("geometry"):
            continue
        features.append({
            "type": "Feature",
            "id": fid,
            "properties": {"field_id": fid},
            "geometry": boundary["geometry"],
        })
    return {"type": "FeatureCollection", "features": features}


def _boundary_line_trace(boundaries: dict[str, dict], field_ids) -> go.Scattergeo:
    """Crisp outlines for every field polygon (holes drawn as separate rings)."""
    lons: list = []
    lats: list = []
    for fid in field_ids:
        boundary = boundaries.get(str(fid))
        if not boundary:
            continue
        for ring in _polygon_rings(boundary.get("geometry")):
            lons.extend([pt[0] for pt in ring] + [None])
            lats.extend([pt[1] for pt in ring] + [None])
    return go.Scattergeo(
        lon=lons, lat=lats, mode="lines", showlegend=False, hoverinfo="skip",
        line=dict(color="#6f7d72", width=0.8),
    )


def _centroid_labels(fields: pd.DataFrame, boundaries: dict[str, dict],
                     color: str = "#243026", size: int = 5,
                     text: bool = True) -> go.Scattergeo:
    """Small centroid dots (and field-id labels) for every mapped field."""
    ids = [str(f) for f in fields["field_id"]]
    mask = [f in boundaries for f in ids]
    sub = fields[mask]
    label = text and len(sub) <= 14
    return go.Scattergeo(
        lon=sub["centroid_lon"], lat=sub["centroid_lat"],
        mode="markers+text" if label else "markers",
        text=[str(f) for f in sub["field_id"]], textposition="top center",
        textfont=dict(size=9, color="#2b3a2f"), hoverinfo="skip", showlegend=False,
        marker=dict(size=size, color=color, line=dict(width=0.4, color="white")),
    )


def _style_geo(fig: go.Figure, height: int = 560) -> go.Figure:
    """Schematic US map: land outline only, no basemap tiles, fit to the fields."""
    fig.update_geos(
        scope="usa", fitbounds="locations",
        showland=True, landcolor="#eef2ee",
        showcountries=True, countrycolor="#cccccc",
        showsubunits=True, subunitcolor="#dddddd",
        showlakes=True, lakecolor="#dce9f2",
    )
    fig.update_layout(
        height=height, template="plotly_white",
        margin=dict(l=10, r=110, t=30, b=10),
        legend=dict(orientation="h", y=1.02, x=0),
    )
    return fig


def texture_class(clay: float | None, sand: float | None) -> str | None:
    """Simplified USDA texture class from clay and sand percentages (heuristic)."""
    clay = _num(clay)
    sand = _num(sand)
    if clay is None or sand is None:
        return None
    silt = max(0.0, 100.0 - clay - sand)
    if clay >= 40:
        if silt >= 40:
            return "Silty clay"
        return "Clay" if sand <= 45 else "Sandy clay"
    if clay >= 27:
        if sand <= 20:
            return "Silty clay loam"
        return "Clay loam" if sand <= 45 else "Sandy clay loam"
    if clay >= 20:
        if sand >= 45:
            return "Sandy clay loam"
        return "Silt loam" if silt >= 50 else "Loam"
    if silt >= 80:
        return "Silt"
    if sand >= 85:
        return "Sand"
    if sand >= 43:
        return "Sandy loam"
    return "Silt loam" if silt >= 50 else "Loam"


def ndvi_variability_table(series: pd.DataFrame) -> pd.DataFrame:
    """Per-field NDVI variability (mean, std, range) from the scene series."""
    if series is None or series.empty or "ndvi" not in series.columns:
        return pd.DataFrame()
    frame = series.copy()
    frame["field_id"] = frame["field_id"].astype(str)
    table = (
        frame.groupby("field_id")
        .agg(mean=("ndvi", "mean"), std=("ndvi", "std"), vmin=("ndvi", "min"),
             vmax=("ndvi", "max"), count=("ndvi", "count"),
             grower=("grower", "first"))
        .reset_index()
    )
    return table


def environmental_stress_table(fields: pd.DataFrame, soil: pd.DataFrame,
                               series: pd.DataFrame) -> pd.DataFrame:
    """Per-field environmental-stress score (0-100) from available components."""
    if fields is None or fields.empty:
        return pd.DataFrame()
    t = fields[["field_id", "grower_slug", "seasonal_precip_mean_mm",
                "gdd_seasonal_mean"]].copy()
    t["field_id"] = t["field_id"].astype(str)

    precip = pd.to_numeric(t["seasonal_precip_mean_mm"], errors="coerce")
    t["water_stress"] = (((WATER_WET_MM - precip) / (WATER_WET_MM - WATER_DRY_MM))
                         .clip(0, 1) * 100.0)
    gdd = pd.to_numeric(t["gdd_seasonal_mean"], errors="coerce")
    t["heat_stress"] = (((gdd - HEAT_LOW_GDD) / (HEAT_HIGH_GDD - HEAT_LOW_GDD))
                        .clip(0, 1) * 100.0)
    t["erosion_stress"] = np.nan
    t["mean_ndvi"] = np.nan
    t["ndvi_std"] = np.nan
    t["veg_stress"] = np.nan

    if soil is not None and not soil.empty and "erosion_risk" in soil.columns:
        er = soil[["field_id", "erosion_risk"]].copy()
        er["field_id"] = er["field_id"].astype(str)
        er["_erosion"] = er["erosion_risk"].astype(str).str.strip().str.lower().map(EROSION_STRESS)
        t = t.merge(er[["field_id", "_erosion"]], on="field_id", how="left")
        t["erosion_stress"] = t["_erosion"]
        t = t.drop(columns=["_erosion"])

    variability = ndvi_variability_table(series)
    if not variability.empty:
        v = variability[["field_id", "mean", "std"]].rename(
            columns={"mean": "_mean", "std": "_std"})
        t = t.merge(v, on="field_id", how="left")
        t["mean_ndvi"] = t["_mean"]
        t["ndvi_std"] = t["_std"]
        t["veg_stress"] = (((VEG_HIGH_NDVI - t["mean_ndvi"]) /
                            (VEG_HIGH_NDVI - VEG_LOW_NDVI)).clip(0, 1) * 100.0)
        t = t.drop(columns=["_mean", "_std"])

    components = ["water_stress", "heat_stress", "erosion_stress", "veg_stress"]
    t["stress"] = t[components].mean(axis=1, skipna=True).round(1)
    return t


def _fig_soil_map(fields: pd.DataFrame, soil: pd.DataFrame,
                  boundaries: dict[str, dict],
                  soil_metrics: pd.DataFrame | None = None) -> go.Figure:
    """Field polygons filled by the Sustainability Index, soil detail in hover.

    The fill answers "where is sustainability high or low" across every scored
    field; the SSURGO texture/drainage/chemistry detail stays in the hover for the
    fields that have soil. Falls back to the soil-health score (and the old hover)
    when the metric table is unavailable, so direct callers still render.
    """
    fig = go.Figure()
    if fields is None or fields.empty:
        return _style_geo(fig)
    fields = fields.copy()
    fields["field_id"] = fields["field_id"].astype(str)
    ids = [f for f in fields["field_id"] if f in boundaries]
    fig.add_trace(_boundary_line_trace(boundaries, ids))

    # SSURGO detail keyed by field id for the hover; empty for fields without soil.
    detail: dict[str, dict] = {}
    if soil is not None and not soil.empty:
        for _, row in soil.iterrows():
            fid = str(row.get("field_id"))
            if fid not in boundaries:
                continue
            scored = soil_health_score(row)
            clay = _num(row.get("avg_clay_pct"))
            sand = _num(row.get("avg_sand_pct"))
            detail[fid] = {
                "grower": row.get("grower_slug"),
                "dominant_soil": scored.get("dominant_soil"),
                "drainage_class": scored.get("drainage_class"),
                "texture": texture_class(clay, sand),
                "clay": clay, "sand": sand,
                "om": scored.get("avg_om_pct"), "ph": scored.get("avg_ph"),
                "soil_health": scored.get("score"),
            }

    # Fill values: the Sustainability Index where present, else soil health.
    metrics = soil_metrics if soil_metrics is not None else pd.DataFrame()
    if metrics is not None and not metrics.empty \
            and "sustainability" in metrics.columns \
            and metrics["sustainability"].notna().any():
        by_sustainability = True
        base = metrics[["field_id", "sustainability"]].copy()
        base["field_id"] = base["field_id"].astype(str)
    else:  # fallback: soil-health fill from the SSURGO detail
        by_sustainability = False
        base = pd.DataFrame(
            [{"field_id": fid, "sustainability": d["soil_health"]}
             for fid, d in sorted(detail.items())])
    base = base[base["field_id"].isin(boundaries)].dropna(subset=["sustainability"])

    if not base.empty:
        fc = _feature_collection(boundaries, base["field_id"].tolist())
        customdata = []
        for fid in base["field_id"]:
            d = detail.get(fid)
            if d is None:
                customdata.append(["—"] * 9)
            else:
                customdata.append([
                    d["grower"] or "—", d["dominant_soil"] or "—",
                    d["drainage_class"] or "—", d["texture"] or "—",
                    "—" if d["clay"] is None else f"{d['clay']:.0f}",
                    "—" if d["sand"] is None else f"{d['sand']:.0f}",
                    "—" if d["om"] is None else f"{d['om']:.1f}",
                    "—" if d["ph"] is None else f"{d['ph']:.2f}",
                    "—" if d["soil_health"] is None else f"{d['soil_health']:.0f}",
                ])
        if by_sustainability:
            color_title = "Sustainability"
            hover_head = ("<b>%{location}</b><br>%{customdata[0]}<br>"
                          "sustainability %{z:.0f}/100<br>"
                          "soil health %{customdata[8]}<br>")
        else:
            color_title = "Soil health"
            hover_head = ("<b>%{location}</b><br>%{customdata[0]}<br>"
                          "soil health %{z:.0f}/100<br>")
        fig.add_trace(go.Choropleth(
            geojson=fc, locations=base["field_id"], z=base["sustainability"],
            colorscale=SOIL_MAP_SCALE, zmin=0, zmax=100,
            marker_line_color="#3f5145", marker_line_width=0.6,
            colorbar=dict(title=color_title, len=0.6, y=0.2, yanchor="bottom",
                          ticksuffix="/100"),
            customdata=customdata,
            hovertemplate=(
                hover_head
                + "%{customdata[1]} · %{customdata[2]}<br>"
                + "texture %{customdata[3]} (clay %{customdata[4]}%, "
                + "sand %{customdata[5]}%)<br>"
                + "OM %{customdata[6]}% · pH %{customdata[7]}<extra></extra>"),
        ))

    fig.add_trace(_centroid_labels(fields, boundaries, size=5, text=True))
    return _caption(_style_geo(fig), CAPTION_SOIL_MAP, bottom=48)


def _fig_stress_map(fields: pd.DataFrame, soil: pd.DataFrame, series: pd.DataFrame,
                    boundaries: dict[str, dict]) -> go.Figure:
    """Field polygons filled by environmental stress, with NDVI variability markers."""
    fig = go.Figure()
    if fields is None or fields.empty:
        return _style_geo(fig)
    fields = fields.copy()
    fields["field_id"] = fields["field_id"].astype(str)
    ids = [f for f in fields["field_id"] if f in boundaries]
    fig.add_trace(_boundary_line_trace(boundaries, ids))

    stress = environmental_stress_table(fields, soil, series)
    if stress is not None and not stress.empty:
        stress = stress[stress["field_id"].isin(boundaries)].copy()
        stress = stress.dropna(subset=["stress"])
        if not stress.empty:
            fc = _feature_collection(boundaries, stress["field_id"].tolist())
            customdata = []
            for _, r in stress.iterrows():
                customdata.append([
                    r.get("grower_slug") or "—",
                    _fmt(_num(r.get("water_stress")), 0),
                    _fmt(_num(r.get("heat_stress")), 0),
                    _fmt(_num(r.get("erosion_stress")), 0),
                    _fmt(_num(r.get("veg_stress")), 0),
                    _fmt(_num(r.get("mean_ndvi")), 3),
                    _fmt(_num(r.get("seasonal_precip_mean_mm")), 0),
                    _fmt(_num(r.get("gdd_seasonal_mean")), 0),
                ])
            fig.add_trace(go.Choropleth(
                geojson=fc, locations=stress["field_id"], z=stress["stress"],
                colorscale=STRESS_MAP_SCALE, zmin=0, zmax=100,
                marker_line_color="#5a5148", marker_line_width=0.6,
                colorbar=dict(title="Stress", len=0.42, y=0.56, yanchor="bottom",
                              ticksuffix="/100"),
                customdata=customdata,
                hovertemplate=(
                    "<b>%{location}</b><br>%{customdata[0]}<br>"
                    "environmental stress %{z:.0f}/100<br>"
                    "water %{customdata[1]} · heat %{customdata[2]} · "
                    "erosion %{customdata[3]} · veg %{customdata[4]}<br>"
                    "mean NDVI %{customdata[5]} · rain %{customdata[6]} mm · "
                    "GDD %{customdata[7]}<extra></extra>"),
            ))

    variability = ndvi_variability_table(series)
    if variability is not None and not variability.empty:
        v = variability.merge(
            fields[["field_id", "centroid_lon", "centroid_lat"]],
            on="field_id", how="left").dropna(subset=["centroid_lon", "centroid_lat"])
        if not v.empty:
            std = pd.to_numeric(v["std"], errors="coerce").fillna(0.0)
            lo, hi = float(std.min()), float(std.max())
            span = (hi - lo) or 1.0
            sizes = 12.0 + (std - lo) / span * 18.0
            fig.add_trace(go.Scattergeo(
                lon=v["centroid_lon"], lat=v["centroid_lat"], mode="markers",
                name="NDVI variability",
                marker=dict(size=sizes, color=std, colorscale="Purples",
                            cmin=lo, cmax=hi, line=dict(width=1.0, color="#241b2e"),
                            colorbar=dict(title="NDVI std", len=0.34, y=0.08,
                                          yanchor="bottom")),
                customdata=[[r["field_id"], r["mean"], r["std"], r["vmin"],
                             r["vmax"], r["count"]] for _, r in v.iterrows()],
                hovertemplate=(
                    "<b>%{customdata[0]}</b> NDVI variability<br>"
                    "std %{customdata[2]:.3f} · mean %{customdata[1]:.3f}<br>"
                    "range %{customdata[3]:.2f}–%{customdata[4]:.2f} over "
                    "%{customdata[5]} scenes<extra></extra>"),
            ))

    fig.add_trace(_centroid_labels(fields, boundaries, size=4, text=True))
    return _style_geo(fig)
