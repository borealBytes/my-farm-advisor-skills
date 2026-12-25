# Assignment #03 — Field-season storyline

## Assignment #03 summary

- **Reusable workflow:** `field-season-storyline` (`scripts/generate_dashboard.py`). It makes four time-aligned panels: Sentinel NDVI, precipitation, temperature/extremes, and cumulative GDD.
- **Prototype:** `il-r1`, 2023; CDL identifies Soybeans (code 5, 99.06%). All-years mode generates 2021–2023, the years with matching CDL, Sentinel, and weather inputs.
- **Inputs under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline`:** `growers/illinois-grower/farms/illinois-farm/derived/tables/illinois_2023_cdl.csv`; `growers/illinois-grower/farms/illinois-farm/fields/il-r1/satellite/sentinel/2023/*/*_ndvi.tif`; `growers/illinois-grower/farms/illinois-farm/fields/il-r1/weather/daily_weather.csv`; and `.../fields/il-r1/boundary/field_boundary.geojson` for in-field NDVI masking.
- **Weather metrics:** seasonal precipitation total, daily mean/min/max temperature, hot/cold threshold counts, dry-spell dates, and cumulative GDD (10°C base, starting after the last in-season Tmin ≤0°C date). The figure also calls out NDVI peak/change and fastest 7-day GDD.
- **Image path relative to `data-pipeline`:** `../field-season-storyline/outputs/assignment-3/field-season-storyline-il-r1-2023.png` (other generated years use the same filename pattern). Matching JSON metrics sit beside each image.
- **Limitations:** 2024–2025 have Sentinel/weather files but no matching field CDL tables, so they are excluded. The 2023 Sentinel series has 9 observations and a 48-day maximum gap; gaps are reported, not interpolated. Frost threshold is a weather marker, not evidence of crop injury.

## Dashboard output

- **Interactive HTML dashboard:** [`outputs/assignment-3/index.html`](outputs/assignment-3/index.html) — self-contained PNGs are embedded in the HTML. The year dropdown switches chart and metrics; **Fit all panels** shows the complete four-panel image, **Full width** enlarges it, and **Download PNG** saves the selected year.
- **2023 prototype:** [`outputs/assignment-3/field-season-storyline-il-r1-2023.png`](outputs/assignment-3/field-season-storyline-il-r1-2023.png)
- **Other CDL-backed years:** `outputs/assignment-3/field-season-storyline-il-r1-2021.png` and `...-2022.png`
- **Path relative to `my-farm-advisor/data-pipeline`:** `../field-season-storyline/outputs/assignment-3/field-season-storyline-il-r1-2023.png`
- Each PNG has a sibling JSON sidecar with selected CDL record, seasonal metrics, events, and coverage checks.

## Rerun

From the repository root, using the data-pipeline virtualenv:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  my-farm-advisor/field-season-storyline/scripts/generate_dashboard.py \
  --grower illinois-grower --farm illinois-farm --field il-r1 \
  --year 2023 \
  --output my-farm-advisor/field-season-storyline/outputs/assignment-3/field-season-storyline-il-r1-2023.png
```

Omit `--year 2023` and pass the output directory to generate every year with matching CDL, Sentinel, and weather inputs for the field:

```bash
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  my-farm-advisor/field-season-storyline/scripts/generate_dashboard.py \
  --grower illinois-grower --farm illinois-farm --field il-r1 \
  --output my-farm-advisor/field-season-storyline/outputs/assignment-3
```

