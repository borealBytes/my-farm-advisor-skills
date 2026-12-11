#!/usr/bin/env python3
"""Farm KPI dashboard: field count, acreage, NDVI, rainfall, soil, sustainability.

A single self-contained Plotly HTML dashboard that rolls the My Farm Advisor EDA
outputs up into headline KPIs and per-grower breakdowns. It reads data the
pipeline has already written and draws it; it downloads nothing and re-computes
no upstream product.

KPIs:

  * Total field count and total acreage - from the field EDA metrics.
  * Average NDVI - the mean of the per-scene NDVI values the NDVI phenology EDA
    already wrote (mean peak NDVI shown alongside).
  * Average rainfall - the seasonal (Apr-Sep) and annual precipitation means.
  * Soil health score - a documented heuristic composite of the SSURGO summary
    components (organic matter, pH, CEC, available water, erosion risk).
  * Sustainability indicators - rotation diversity and balance, organic matter,
    erosion and pH health, and the seasonal water-vs-heat balance.

Each KPI carries its own coverage label because the KPIs do not share one
population: field count, acreage, and rainfall cover all fields, while NDVI and
soil cover only the fields with downloaded data.

Inputs (read from the canonical runtime tree, never downloaded here):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/field-eda/output/<run-name>/
  field_metrics.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/ndvi-phenology-eda/output/<run-name>/
  field_phenology_metrics.csv, seasonal_series.csv
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/farms/<farm>/fields/<field>/soil/ssurgo_summary.csv

Outputs (one run under the EDA tree):

${DATA_PIPELINE_DATA_ROOT}/data-pipeline/eda/farm-kpi-dashboard/output/<run-name>/
  farm_kpi_dashboard.html   the interactive dashboard page
  farm_kpi_metrics.json     the computed KPI values, per grower and overall
  manifest.json             params, inputs, artifacts, caveats

The page inlines the Plotly.js bundle, so it is self-contained and can be served
privately. Pass --share-dir to also copy the page into a dashboard-share folder.

Usage:
  export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
  python generate_farm_kpi_dashboard.py --run-name assignment-3
"""

from __future__ import annotations

import argparse
import hashlib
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

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import plotly.io as pio  # noqa: E402

_SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS))
sys.path.insert(0, str(_SCRIPTS / "lib"))

from paths import DATA_ROOT, GROWERS_ROOT  # noqa: E402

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


def _plotly_bundle() -> str:
    import plotly.offline as po

    return po.get_plotlyjs()


def _fig_div(fig: go.Figure, div_id: str) -> str:
    return pio.to_html(
        fig, full_html=False, include_plotlyjs=False, div_id=div_id,
        config={"displaylogo": False, "responsive": True},
    )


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
    return fig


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


def _panel(title: str, note: str, fig: go.Figure, div_id: str) -> str:
    return (
        f'<section class="panel"><h2>{title}</h2>'
        f'<p class="note">{note}</p>{_fig_div(fig, div_id)}</section>'
    )


def _page(kpis: dict, blocks: list[str], footer: str) -> str:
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
  .kpis {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; margin:20px 0; }}
  .kpi {{ background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:14px 16px; }}
  .kpi-label {{ display:block; font-size:12px; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); }}
  .kpi-value {{ display:block; font-size:30px; font-weight:700; margin:6px 0 2px; letter-spacing:-.02em; }}
  .kpi-meta {{ display:block; font-size:12px; color:var(--muted); }}
  .grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; }}
  .panel {{ background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:16px 18px; margin:0; }}
  .panel.wide {{ grid-column:1 / -1; }}
  .panel h2 {{ font-size:15px; margin:0 0 4px; }}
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
  {_kpi_cards(kpis)}
  <div class="grid">
    {''.join(blocks)}
  </div>
  <footer>{footer}</footer>
</div>
</body>
</html>
"""


def build_dashboard(kpis: dict, fields: pd.DataFrame) -> str:
    growers = kpis["growers"]
    soil_fields = kpis["soil_fields"]
    ndvi_fields = kpis["ndvi_fields"]

    blocks = [
        _panel("Fields by grower", "Field count for each grower.",
               _fig_fields_acreage(kpis), "kpi_fields"),
        _panel("Acreage by grower", "Total field acreage per grower.",
               _fig_acreage(kpis), "kpi_acreage"),
    ]
    blocks.append(_panel(
        "Average NDVI by grower",
        "Mean of cloud-screened scene NDVI (bars) with the mean peak NDVI (diamonds). "
        "Only fields with downloaded scenes are covered.",
        _fig_ndvi(kpis), "kpi_ndvi"))
    blocks.append(_panel(
        "Average rainfall by grower",
        "Seasonal (Apr–Sep) and annual precipitation, per-field NASA POWER means.",
        _fig_rainfall(kpis), "kpi_rain"))
    blocks.append(_panel(
        "Soil health score by field",
        "Heuristic composite (/100) of organic matter, pH, CEC, available water, and erosion risk.",
        _fig_soil_health_by_field(kpis), "kpi_soil"))
    blocks.append(_panel(
        "Soil health sub-scores by grower",
        "Component sub-scores averaged per grower; only growers with soil data appear.",
        _fig_soil_radar(kpis), "kpi_soil_radar"))
    blocks.append(_panel(
        "Sustainability — rotation",
        "Rotation diversity (Shannon vs ln 5) and corn–soy balance (100 = even split).",
        _fig_sustainability_rotation(kpis), "kpi_sust_rot"))
    blocks.append(_panel(
        "Sustainability — soil quality",
        "Soil quality indicators per grower; only growers with soil data appear.",
        _fig_sustainability_soil(kpis), "kpi_sust_soil"))
    blocks.append(_panel(
        "Sustainability — water vs heat",
        "Seasonal rainfall against accumulated heat (GDD) for every field.",
        _fig_water_heat(fields, growers), "kpi_water_heat"))
    blocks.append(
        '<section class="panel wide"><h2>Field map — data coverage</h2>'
        '<p class="note">Field centroids colored by grower; hover shows which layers '
        'are available. Schematic, not a tiled basemap.</p>'
        + _fig_div(_fig_map(fields, growers, soil_fields, ndvi_fields), "kpi_map")
        + '</section>'
    )

    footer = (
        f"{kpis['overall']['fields']} fields · {kpis['overall']['growers']} growers · "
        "generated by <code>generate_farm_kpi_dashboard.py</code> · runtime artifact, not committed."
    )
    return _page(kpis, blocks, footer)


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

    kpis = compute_kpis(fields, soil, pheno, series)
    html = build_dashboard(kpis, fields)
    (out_dir / "farm_kpi_dashboard.html").write_text(html, encoding="utf-8")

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
    ]

    artifacts = [
        {"file": "farm_kpi_dashboard.html", "kind": "page",
         "story": "Interactive KPI dashboard: field count, acreage, NDVI, rainfall, soil health, and sustainability."},
        {"file": "farm_kpi_metrics.json", "kind": "table",
         "story": "Computed KPI values, per grower and overall, with the soil-score scales."},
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
