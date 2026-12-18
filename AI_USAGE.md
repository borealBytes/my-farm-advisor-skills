# AI Tool Usage

How I used AI tools while building this project. I used an AI coding assistant
(OpenCode) as a review and acceleration aid: it explained errors, proposed
options, and drafted text. Every change it suggested was reviewed, run, and
verified against the repository's own validator (`./scripts/validate.sh`) and the
generated runtime outputs before I kept it. The AI did not invent data or make
the final analytical calls.

## Debugging Python errors

I used it to read tracebacks from the data-pipeline generators and explain the
cause — for example the `ModuleNotFoundError` from running a generator with the
system Python instead of the runtime venv, and import-order issues around
`DATA_PIPELINE_DATA_ROOT`. I applied the fixes and re-ran to confirm.

## Improving visualizations

It suggested clearer Plotly encodings — a shared concern colour scale so
higher-is-better and higher-is-worse soil metrics share one ramp, readable hover
text, and consistent titles and notes on every panel.

## Explaining geospatial workflows

I used it to explain how field boundaries, SSURGO map units, and centroids flow
into the schematic maps, and why the pages stay self-contained (no basemap tiles
or CDN assets) so private grower data never leaves the machine.

## Generating alternative analytical ideas

It helped brainstorm additional panels and metrics — the five soil-health
metrics, the weather-to-NDVI outcome panel, and the data-derived Key findings
narrative — and I checked each against the data the pipeline actually produces.

## Improving dashboard layout structure

It helped group the panels into the five named sections (KPI, Exploratory
Visualizations, Geospatial Analysis, Weather Health, Soil Health) plus the
closing Key findings narrative, and keep the static page and the Dash app
sharing one section list.
