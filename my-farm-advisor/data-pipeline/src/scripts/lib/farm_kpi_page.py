"""Static HTML page assembly for the farm and grower KPI dashboards.

The page-building helpers used to live inside
``generate_farm_kpi_dashboard.py``. They are shared here so the all-growers
generator and the grower-level generator (``generate_grower_kpi_dashboard.py``)
render the same dashboard from one implementation instead of two copies.

The KPI math and every figure stay in ``farm_kpi.py``; this module only turns
them into the self-contained HTML page plus the metrics JSON and manifest that
sit beside it. Nothing here downloads data or writes on import: ``build_dashboard``
returns an HTML string, and ``write_outputs`` writes the three runtime artifacts.

The default ``title``/``heading``/``lede`` frame the all-growers page as a
sustainability dashboard; the grower generator overrides them to name the grower.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

try:  # Imported as a top-level module from scripts/lib on sys.path.
    from farm_kpi import (
        AWC_CV_REF,
        AWC_REF_IN,
        CAVEATS,
        CEC_REF,
        CLAY_CV_REF,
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
        _json_records,
        _plotly_bundle,
        _rel,
        _sha256,
        key_findings,
        soil_metric_coverage,
        soil_metric_means,
        soil_metric_table,
        sustainability_summary,
        weather_outcome_table,
        weather_seasonal_table,
    )
except ImportError:  # Imported as part of the scripts.lib package.
    from .farm_kpi import (
        AWC_CV_REF,
        AWC_REF_IN,
        CAVEATS,
        CEC_REF,
        CLAY_CV_REF,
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
        _json_records,
        _plotly_bundle,
        _rel,
        _sha256,
        key_findings,
        soil_metric_coverage,
        soil_metric_means,
        soil_metric_table,
        sustainability_summary,
        weather_outcome_table,
        weather_seasonal_table,
    )


# Default page chrome. The values below reproduce the all-growers page exactly;
# the grower generator overrides them to name the grower.
# Default page chrome. The grower generator overrides these to name the grower.
DEFAULT_TITLE = "My Farm Advisor — Sustainability dashboard"
DEFAULT_HEADING = "Sustainability dashboard"
DEFAULT_KICKER = "Interactive · Plotly"
DEFAULT_LEDE = (
    "How sustainable is this operation, what drives it, and where should we act?\n"
    "      The Sustainability Index is a composite of four levers — rotation diversity,\n"
    "      rotation balance, climate resilience, and soil health — and Conservation\n"
    "      Priority flags where intervention earns the most. Each KPI carries its own\n"
    "      data coverage."
)
DEFAULT_FOOTER_SOURCE = "generate_farm_kpi_dashboard.py"


# --------------------------------------------------------------------------- #
# page assembly
# --------------------------------------------------------------------------- #


def _kpi_cards(kpis: dict, summary: dict | None = None) -> str:
    """The six-card sustainability scorecard, as one HTML section.

    ``summary`` comes from ``sustainability_summary`` so the cards match the
    metrics JSON; the operation-context numbers (field count, acreage) move to
    the KPI panels, and Coverage keeps the "KPIs do not share one population" note.
    """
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
    items = "\n".join(
        f'<div class="kpi"><span class="kpi-label">{label}</span>'
        f'<span class="kpi-value">{value}</span>'
        f'<span class="kpi-meta">{meta}</span></div>'
        for label, value, meta in cards
    )
    return f'<section class="kpis">{items}</section>'


def _panel(title: str, note: str, fig, div_id: str, wide: bool = False) -> str:
    """One titled panel wrapping a Plotly figure."""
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
        '<p class="note">The sustainability narrative behind the panels: the headline '
        'index, what drives it, where to act, climate resilience, the soil foundation, '
        'and the coverage gaps. Derived from the same data as the panels; read the soil '
        'and correlation statements as exploratory.</p>'
        + "".join(parts) + '</section>'
    )


def _page(kpis: dict, sections: list[dict], footer: str, *,
          title: str = DEFAULT_TITLE, heading: str = DEFAULT_HEADING,
          kicker: str = DEFAULT_KICKER, lede: str = DEFAULT_LEDE) -> str:
    """Wrap the section blocks in the self-contained HTML document."""
    rendered = []
    for section in sections:
        parts = [
            '<section class="section">',
            f'<h2 class="section-title">{section["title"]}</h2>',
        ]
        if section.get("cards"):
            parts.append(_kpi_cards(kpis, section.get("summary")))
        parts.append(f'<div class="grid">{"".join(section["panels"])}</div>')
        parts.append('</section>')
        rendered.append("".join(parts))
    body = "\n  ".join(rendered)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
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
    <span class="kicker">{kicker}</span>
    <h1>{heading}</h1>
    <p class="lede">{lede}</p>
  </header>
  {body}
  <footer>{footer}</footer>
</div>
</body>
</html>
"""


def build_dashboard(kpis: dict, fields, soil, pheno, series, weather, boundaries,
                    soil_metrics=None, *, title: str = DEFAULT_TITLE,
                    heading: str = DEFAULT_HEADING, lede: str = DEFAULT_LEDE,
                    footer_source: str = DEFAULT_FOOTER_SOURCE) -> str:
    """Assemble the full dashboard page from the loaded frames.

    ``fields``/``soil``/``pheno``/``series``/``weather``/``boundaries`` may be
    pre-filtered (for example to one grower); the figures and Key findings then
    describe only what those frames contain.
    """
    growers = kpis["growers"]
    soil_fields = kpis["soil_fields"]
    ndvi_fields = kpis["ndvi_fields"]
    if soil_metrics is None:
        soil_metrics = soil_metric_table(fields, soil, series)
    summary = sustainability_summary(soil_metrics)

    seasonal = weather_seasonal_table(weather)
    outcome = weather_outcome_table(series, seasonal)

    kpi_panels = [
        _panel(
            "Sustainability Index by field",
            "Per-field Sustainability Index (/100), highest at top, coloured by grower. The "
            "index is the mean of the rotation, balance, climate, and soil levers, so every "
            "field is scored; hover lists the lever components and whether soil contributed.",
            _fig_sustainability_index(soil_metrics, growers), "kpi_sust_index", wide=True),
        _panel(
            "Sustainability — rotation",
            "Rotation diversity (Shannon vs ln 5) and corn–soy balance (100 = even split) per "
            "grower — the two rotation levers behind the index.",
            _fig_sustainability_rotation(kpis), "kpi_sust_rot"),
        _panel(
            "Sustainability — soil quality",
            "Soil quality indicators per grower; only growers with soil data appear.",
            _fig_sustainability_soil(kpis), "kpi_sust_soil"),
        _panel(
            "Sustainability — water vs heat",
            "Seasonal rainfall against accumulated heat (GDD) for every field — the climate "
            "exposure behind the climate-balance lever.",
            _fig_water_heat(fields, growers), "kpi_water_heat"),
        _panel("Fields by grower", "Operation context: field count for each grower.",
               _fig_fields_acreage(kpis), "kpi_fields"),
        _panel("Acreage by grower", "Operation context: total field acreage per grower.",
               _fig_acreage(kpis), "kpi_acreage"),
        _panel(
            "Average NDVI by grower",
            "Mean of cloud-screened scene NDVI (bars) with the mean peak NDVI (diamonds). "
            "Only fields with downloaded scenes are covered.",
            _fig_ndvi(kpis), "kpi_ndvi"),
        _panel(
            "Average rainfall by grower",
            "Seasonal (Apr–Sep) and annual precipitation, per-field NASA POWER means — "
            "context for the climate lever.",
            _fig_rainfall(kpis), "kpi_rain"),
        _panel(
            "Soil health score by field",
            "Heuristic composite (/100) of organic matter, pH, CEC, available water, and "
            "erosion risk — the soil lever of the index.",
            _fig_soil_health_by_field(kpis), "kpi_soil"),
        _panel(
            "Soil health sub-scores by grower",
            "Component sub-scores averaged per grower; only growers with soil data appear.",
            _fig_soil_radar(kpis), "kpi_soil_radar"),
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
            "Geospatial — sustainability & soil",
            "Field polygons filled by the Sustainability Index, with dominant soil, drainage "
            "class, texture, and soil-health detail in hover. Every scored field is filled; "
            "the six SSURGO fields carry the soil detail. Schematic map, no basemap tiles.",
            _fig_soil_map(fields, soil, boundaries, soil_metrics), "kpi_soil_map"),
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
        {"title": "KPI", "cards": True, "summary": summary, "panels": kpi_panels},
        {"title": "Exploratory Visualizations", "panels": exploratory_panels},
        {"title": "Geospatial Analysis", "panels": geospatial_panels},
        {"title": "Weather Health", "panels": weather_panels},
        {"title": "Soil Health", "panels": soil_panels},
        {"title": "Key findings", "panels": [findings_panel] if findings_panel else []},
    ]

    footer = (
        f"{kpis['overall']['fields']} fields · {kpis['overall']['growers']} growers · "
        f"generated by <code>{footer_source}</code> · runtime artifact, not committed."
    )
    return _page(kpis, sections, footer, title=title, heading=heading, lede=lede)


# --------------------------------------------------------------------------- #
# outputs
# --------------------------------------------------------------------------- #


def write_outputs(*, out_dir: Path, html: str, page_file: str, metrics_file: str,
                  action: str, params: dict, kpis: dict, soil_metrics, soil, series,
                  weather, boundaries, eda_dir: Path, pheno_dir: Path,
                  page_story: str, metrics_story: str,
                  share_dir: Path | None = None) -> dict:
    """Write the HTML page, metrics JSON, and manifest; return a summary dict.

    Both generators call this so the artifact set, the metrics payload, and the
    manifest stay identical in shape. ``page_file``/``metrics_file``/``action``/
    ``params`` and the two story strings let each generator name its own output.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / page_file).write_text(html, encoding="utf-8")

    seasonal = weather_seasonal_table(weather)
    outcome = weather_outcome_table(series, seasonal)
    baseline_years = (sorted(int(y) for y in seasonal["year"].unique())
                      if not seasonal.empty else [])
    summary = sustainability_summary(soil_metrics)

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
        "sustainability": {
            "index_mean": summary["sustainability"],
            "levers": {
                "rotation_diversity": summary["rotation_diversity"],
                "rotation_balance": summary["rotation_balance"],
                "climate_balance": summary["climate_balance"],
                "soil_health": summary["soil_health"],
            },
            "conservation_priority_mean": summary["conservation_priority"],
            "per_grower_index": summary["per_grower"],
            "fields_scored": summary["scored"],
            "fields_total": summary["fields"],
            "soil_fields": summary["soil_fields"],
        },
        "soil_metrics": _json_records(soil_metrics),
        "weather_context": {
            "gdd_base_c": GDD_BASE_C,
            "season_months": list(WEATHER_SEASON_MONTHS),
            "anomaly_baseline_years": baseline_years,
            "outcome_field_years": int(len(outcome)),
        },
    }
    (out_dir / metrics_file).write_text(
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
        {"file": page_file, "kind": "page", "story": page_story},
        {"file": metrics_file, "kind": "table", "story": metrics_story},
    ]
    manifest = {
        "action": action,
        "params": params,
        "inputs": inputs,
        "artifacts": [{**a, "path": str(out_dir / a["file"])} for a in artifacts],
        "kpis": kpis["overall"],
        "caveats": CAVEATS,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if share_dir:
        share_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out_dir / page_file, share_dir / page_file)

    missing = [a["file"] for a in artifacts if not (out_dir / a["file"]).exists()]
    if missing:
        raise SystemExit("artifact check failed; missing: " + ", ".join(missing))

    return {
        "action": action,
        "output_dir": str(out_dir),
        "share_dir": str(share_dir) if share_dir else None,
        "fields": kpis["overall"]["fields"],
        "growers": kpis["overall"]["growers"],
        "avg_ndvi": kpis["overall"]["ndvi_scene_mean"],
        "avg_rainfall_mm": kpis["overall"]["rainfall_seasonal_mm"],
        "avg_soil_health": kpis["overall"]["soil_health_mean"],
        "files": [a["file"] for a in artifacts] + ["manifest.json"],
    }
